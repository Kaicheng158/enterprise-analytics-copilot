"""Synthetic, independently calculated acceptance cases for full-scope sales checks."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from backend.local_tables import operating_import as op
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook
from tests.test_import_adversity import select, digest

TX = ["InvoiceDate", "StockCode", "Quantity", "UnitPrice", "InvoiceNo", "Description"]
DAILY = ["Date", "Product", "Quantity", "SalesAmount", "RefundAmount", "NetVariableCost"]


class FullSales(TestCase):
    def setUp(self):
        directory = TemporaryDirectory(prefix="eac-weekly-sales-")
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)

    def source(self, rows, ext="csv"):
        path = self.path / ("synth." + ext)
        if ext == "csv":
            with path.open("w", newline="", encoding="utf-8-sig") as output:
                csv.writer(output).writerows(rows)
        else:
            workbook(path, [rows])
        return path

    @staticmethod
    def read(path, **edits):
        choices = dict(select(path), **edits)
        return op.read(path, digest(path), choices)

    def test_recent_scope_reconciles_signed_lines_without_inventing_cost_or_zero(self):
        for ext in ("csv", "xlsx"):
            with self.subTest(ext=ext):
                path = self.source([TX,
                    ["2025-12-29", "Z", 500, "100.00", 1, "Private"],
                    ["2026/1/5 9:07", "A", 10, "0.125", 2, "Private"],
                    ["2026-01-05T11:04:59", "A", -1, "0.25", 2, "Private"],
                    ["2026-01-05", "B", 99, "0", 2, "Private"],
                    ["2026-01-05", "B", 9, "21.01", 2, "Private"],
                    ["2026-01-18", "C", 3, "4.50", 4, "Private"],
                    ["2026-01-18", "C", 1, "-0.01", 4, "Private"]],ext)
                option = op.inspect(path)["options"][0]
                self.assertTrue(option["transactions"])
                self.assertEqual((option["from"], option["through"]), ("2025-12-29", "2026-01-18"))
                response = self.read(path, period="recent", basis="net")
                report = response["report"]
                stats = report["summary"]["products"]
                self.assertEqual((stats["rows"],stats["included"],stats["excluded"],stats["groups"]), (7,6,1,3))
                self.assertEqual(report["findings"], [["reversal","A",25,"2026-01-05"],
                                                       ["reversal","C",1,"2026-01-12"]])
                self.assertEqual(report["total"], 2)
                self.assertEqual(response["gaps"], [["products","","transaction_cost"]])
                self.assertTrue(all(r["contribution"] is None for r in report["products"]))
                self.assertEqual([w["qty"] for w in stats["weeks"]], [19,3])
                self.assertEqual([w["net"] for w in stats["weeks"]], [19009,1349])
                self.assertEqual([w["days"] for w in stats["weeks"]], [1,1])
                self.assertEqual(report["products"][0]["rank"], 1)
                self.assertEqual(response["evidence"]["products"]["rows"][0][0], 4)
                self.assertNotIn("Private", json.dumps(response))
                single = self.read(path,period="single",basis="net")["report"]
                self.assertEqual(single["summary"]["products"]["included"], 2)
                self.assertEqual(single["products"][0]["sku"], "C")
                with self.assertRaisesRegex(Stop,"confirm"):
                    self.read(path,period="recent",basis="gross")
                with self.assertRaisesRegex(Stop,"confirm"):
                    self.read(path,period="auto",basis="net")

    def test_transactions_ignore_unused_columns_and_reject_reused_line_ids(self):
        header = TX + ["RecordID", "RefundAmount", "NetVariableCost"]
        first = ["2026-01-18","A",1,"1.99",12,"Hidden","R1","1066.45","975.43"]
        last = ["2026-01-18","A",1,"1.99",12,"Hidden","R2","1066.45","975.43"]
        path = self.source([header, first, last])
        response = self.read(path,period="single",basis="net")
        self.assertNotIn("1066.45", json.dumps(response))
        self.assertNotIn("975.43", json.dumps(response))
        self.assertEqual(response["report"]["products"][0]["net"],398)
        last[6] = "R1"
        duplicate = self.read(self.source([header,first,last]),period="single",basis="net")
        self.assertEqual(duplicate["gaps"],[["products","G3","duplicate"]])
        self.assertEqual(duplicate["evidence"]["products"]["rows"],[])

    def test_complete_tied_ledger_counts_all_losses_and_replays_late_evidence(self):
        # Beyond the old 100-product / 2,000-row boundary, tied leaders far
        # outside the initial evidence cache still have to appear first.
        records = [DAILY]
        for code in range(251):
            for day in range(5,19):
                records.append([f"2026-01-{day:02d}", f"A{code:03d}", 1, 20, 0, 21+code])
        for ext in ("csv", "xlsx"):
            with self.subTest(ext=ext):
                path = self.source(records,ext)
                response = self.read(path)
                report = response["report"]
                self.assertEqual(report["total"],502)
                self.assertEqual(len(report["products"]),40)
                self.assertEqual(report["findings"][0], ["loss","A250",175700,"2026-01-05"])
                self.assertEqual(report["products"][0]["rows"],list(range(3502,3509)))
                self.assertEqual(response["evidence"]["products"]["rows"][0][0],3502)
                stats = report["summary"]["products"]
                self.assertEqual(stats["groups"],502)
                self.assertEqual(stats["weeks"][0]["contribution"], -251*126*700)
                self.assertEqual(stats["weeks"][1]["qty"], 251*7)
                self.assertEqual(stats["weeks"][1]["items"],251)

    def test_partial_daily_coverage_withholds_leader_and_never_fills_missing_money(self):
        records = [DAILY] + [[f"2026-01-{n}", "A", 10, 1, 0, 11] for n in range(12,19)]
        records.append(["2026-01-18", "B", 0, 10, 0, ""])
        result = self.read(self.source(records),period="single")
        self.assertIn(["products","F9","missing"],result["gaps"])
        self.assertIn(["products","","coverage"],result["gaps"])
        report = result["report"]
        self.assertEqual(report["state"],"incomplete")
        self.assertEqual(report["findings"],[])
        self.assertTrue(all(not r["leader"] and r["rank"] is None for r in report["products"]))
        self.assertIsNone(report["summary"]["products"]["weeks"][0]["contribution"])
        records[-1][-1] = 0
        duplicate = self.read(self.source(records + [records[-1]]),period="single")
        self.assertEqual(duplicate["gaps"],[["products","10","duplicate"]])

    def test_empty_week_is_not_zero_and_formula_or_date_cannot_be_price(self):
        path = self.source([TX,["46040.5","A",4,"2.99",1,"Hidden"]],"xlsx")
        response = self.read(path,period="recent",basis="net")
        first, second = response["report"]["summary"]["products"]["weeks"]
        self.assertIsNone(first["net"])
        self.assertEqual(second["net"],1196)
        with ZipFile(path) as book:
            original = {part:book.read(part) for part in book.namelist()}
        for cell, code in ((b'<c r="D2" t="d"><v>2026-01-18</v></c>',"date_measure"),
                           (b'<c r="D2"><f>1+1</f><v>2</v></c>',"formula"),
                           (b'<c r="D2" t="b"><v>0</v></c>',"boolean")):
            with ZipFile(path,"w",ZIP_DEFLATED) as book:
                for key, data in original.items():
                    book.writestr(key,data.replace(b'<c r="D2" t="inlineStr"><is><t>2.99</t></is></c>',cell))
            result = self.read(path,period="recent",basis="net")
            self.assertEqual(result["gaps"],[["products","" if code=="boolean" else "D2",code]])
            self.assertEqual(result["report"]["products"],[])

    def test_precise_transaction_amounts_and_required_scope(self):
        for ext, price, quantity, expected in (
            ("xlsx","1.9500000000000002",1,195), ("xlsx","8.3000000000000004E-02",10,83),
            ("xlsx","1.955",1,None), ("csv","0.005",1,None), ("csv","0.005",2,1),
            ("csv","-1.99",-1,None), ("csv","1.9500000000000002",1,None)):
            with self.subTest(ext=ext,price=price,quantity=quantity):
                path = self.source([TX,["2026-01-17","A",quantity,price,1,""]],ext)
                result = self.read(path,period="single",basis="net")
                if expected is None:
                    self.assertEqual(result["gaps"],[["products","D2","money"]])
                else:
                    self.assertEqual(result["report"]["products"][0]["net"], expected)
        path = self.source([TX,["2026-01-12","A",3,1,1,""],["2026-01-12","B",4,2,1,""]])
        with patch("backend.local_tables.operating_sales.MAX_ROWS",1):
            over = self.read(path,period="single",basis="net")
        self.assertEqual(over["report"]["products"],[])
        self.assertEqual(over["gaps"],[["products","3","limit"]])
        self.assertFalse(over["evidence"]["products"]["rows"])
