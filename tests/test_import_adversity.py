"""Additional synthetic checks for the confirmed, whole-file Studio importer."""
import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile, ZIP_DEFLATED

from backend.local_tables import operating_import as ingest
from scripts.verify_table_brief import workbook


STOCK = ["Batch", "Product", "Received", "AsOf", "OnHand", "UnitCost", "Shipped14D", "Currency"]
LOT = ["L1", "A", "2025-01-01", "2026-01-18", "19", "89", "0", "AUD"]
BILL = ["InvoiceID", "DueDate", "InvoiceAmount", "Paid", "Credit", "IsDisputed", "Currency"]
INVOICE = ["I1", "2025-12-01", "50.07", "10.04", "20.02", "no", "AUD"]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def select(path):
    info = ingest.read(path, digest(path), None)
    chosen = {}
    for option in info["options"]:
        if not option["uncertain"] and not option["missing"]:
            chosen[option["kind"]] = dict(sheet=option["sheet"],
                                           mapping={k: v[0] for k, v in option["columns"].items()})
    return dict(through="2026-01-18", currency="AUD", basis="gross", age=60, cycle=30,
                confirmed=True, chosen=chosen)


class ImportBoundaries(TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="eac-asset-boundary-")
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name, "orders.xlsx")

    def rewrite_cost(self, cell):
        workbook(self.path, [[STOCK, LOT], [BILL, INVOICE]])
        with ZipFile(self.path) as z:
            files = {name: z.read(name) for name in z.namelist()}
        part = "xl/worksheets/t1.xml"
        old = b'<c r="F2" t="inlineStr"><is><t>89</t></is></c>'
        self.assertIn(old, files[part])
        files[part] = files[part].replace(old, cell)
        with ZipFile(self.path, "w", ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data)

    def result(self):
        return ingest.read(self.path, digest(self.path), select(self.path))

    def test_one_bad_measure_cannot_hide_independent_receivables(self):
        for cell in (b'<c r="F2" t="e"><v>#N/A</v></c>',
                     b'<c r="F2" t="b"><v>0</v></c>',
                     b'<c r="F2" t="d"><v>2026-01-05T00:00:00</v></c>',
                     b'<c r="F2"><f>1+1</f><v>2</v></c>'):
            with self.subTest(cell=cell):
                self.rewrite_cost(cell)
                result = self.result()
                self.assertEqual(result["report"]["stock"], [])
                self.assertEqual(result["report"]["missing"], ["stock"])
                self.assertEqual(result["report"]["invoices"][0]["balance"], 2001)
                self.assertEqual(result["report"]["findings"], [["overdue", "I1", 2001, 48]])
                self.assertFalse(result["evidence"]["stock"]["rows"])

    def test_stock_total_must_survive_json_and_browser_display(self):
        path = self.path.with_suffix(".csv")
        for cost, expected in (("0", 0), ("0.01", 99_999_999), ("99999999.99", None)):
            with self.subTest(cost=cost):
                with path.open("w", newline="") as f:
                    csv.writer(f).writerows([STOCK, [*LOT[:4], "99999999", cost, *LOT[6:]]])
                result = ingest.read(path, digest(path), select(path))
                if expected is None:
                    self.assertEqual(result["report"]["stock"], [])
                    self.assertIn("limit", [gap[2] for gap in result["gaps"]])
                else:
                    self.assertEqual(result["report"]["stock"][0]["tied"], expected)

    def test_mixed_currency_and_repeated_bills_do_not_offset(self):
        for invoice in (INVOICE, ["I2", *INVOICE[1:-1], "USD"],
                        ["I2", "2026-01-01", "50.01", "20", "30.02", "no", "AUD"]):
            with self.subTest(invoice=invoice):
                workbook(self.path, [[STOCK, LOT], [BILL, INVOICE, invoice]])
                result = self.result()
                self.assertEqual(result["report"]["invoices"], [])
                self.assertEqual(result["evidence"]["invoices"]["rows"], [])
                self.assertEqual(result["report"]["findings"], [["stale", "A · L1", 169100, 382]])
                self.assertEqual(result["report"]["missing"], ["invoices"])

    def test_unselected_sheet_never_returns_evidence_or_finding(self):
        workbook(self.path, [[STOCK, LOT], [BILL, INVOICE]])
        settings = select(self.path)
        del settings["chosen"]["stock"]
        answer = ingest.read(self.path, digest(self.path), settings)
        self.assertEqual(set(answer["evidence"]), {"invoices"})
        self.assertEqual(answer["report"]["stock"], [])
        self.assertEqual(answer["report"]["findings"], [["overdue", "I1", 2001, 48]])

    def test_reject_role_reassignment_bool_indices_and_changed_source(self):
        workbook(self.path, [[STOCK, LOT], [BILL, INVOICE]])
        first = digest(self.path)
        for altered in ("bool", "other_sheet", "swap", "omit"):
            settings = select(self.path)
            entry = settings["chosen"]["invoices"]
            if altered == "bool":
                entry["sheet"] = True
            if altered == "other_sheet":
                entry["sheet"] = 0
            if altered == "swap":
                entry["mapping"].update(paid=4, credit=3)
            if altered == "omit":
                del entry["mapping"]["currency"]
            with self.subTest(altered=altered), self.assertRaisesRegex(ingest.Stop, "confirm"):
                ingest.read(self.path, first, settings)
        settings = select(self.path)
        workbook(self.path, [[STOCK, LOT], [BILL, ["another", *INVOICE[1:]]]])
        with self.assertRaisesRegex(ingest.Stop, "changed"):
            ingest.read(self.path, first, settings)
