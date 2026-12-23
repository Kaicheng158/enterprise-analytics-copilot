"""Bounded worksheet suggestions on generated workbooks, independent of browser state."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from backend.local_tables.discovery import discover
from backend.local_tables.reader import catalog
from scripts.verify_table_brief import inputs, workbook


SALES = [["日期", "销售额", "Private note"], ["2025-03-10", "72", "Secret value"]]
ORDERS = [["Date", "Quantity", "Unit Price", "Customer ID"], ["2025-03-10", 3, 24, ""]]
CARRIER = [["Carrier", "DeliveryCost"], ["A", 7]]


class SheetDiscoveryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "book.xlsx"

    def write(self, sheets, **parts):
        workbook(self.path, sheets)
        if parts:
            with ZipFile(self.path) as z:
                data = {name: z.read(name) for name in z.namelist()}
            with ZipFile(self.path, "w") as z:
                for name, body in {**data, **parts}.items():
                    z.writestr(name, body)

    def discover(self):
        return discover(self.path, catalog(self.path))

    def test_existing_supported_shapes(self):
        expected = [["list", "audience"], ["lines"], ["amount"], ["inbound", "storage", "delivery"]]
        for case, families in zip(inputs(self.root), expected, strict=True):
            source = case[0]
            suggestions = discover(source, catalog(source))
            self.assertEqual([s["family"] for s in suggestions], families)
            self.assertTrue(all(s["kind"] == "recommended" for s in suggestions))

    def test_reference_cues_do_not_promote_arbitrary_names_or_expose_values(self):
        titles = ["Instructions", "Answers", "汇总表", "Notes", "分析结果", "Report", "Sheet1", "Raw Data"]
        self.write([SALES] * 6 + [[["Plain title"], *SALES], [["A", "B"], [1, 2]]])
        sheets = [(name, entry[1]) for name, entry in zip(titles, catalog(self.path), strict=True)]
        result = discover(self.path, sheets)
        self.assertEqual([c["kind"] for c in result], ["reference"] * 6 + ["recommended", "unknown"])
        self.assertEqual(result[6], dict(kind="recommended", family="amount",
                                         fields=["date", "amount"], header=2))
        self.assertNotIn("Secret", str(result))
        self.assertNotIn("Private", str(result))

    def test_requires_data_and_recognized_shape(self):
        self.write([[SALES[0]], [["Customer ID", "Order ID"], ["C", "O"]],
                    [["Date", "Revenue (%)"], ["2025-01-10", 1]],
                    [["Read Me"], *ORDERS], [["date", "revenue"], ["not-a-date", "five"]]])
        result = self.discover()
        self.assertFalse(any(c["kind"] == "recommended" for c in result))
        self.assertEqual(result[3]["kind"], "reference")

    def test_same_grain_and_different_sales_grains_need_review(self):
        for other in [SALES, ORDERS]:
            with self.subTest(other=other[0]):
                self.write([SALES, other, CARRIER])
                self.assertEqual([s["kind"] for s in self.discover()],
                                 ["ambiguous", "ambiguous", "recommended"])

    def test_unnamed_totals_and_dirty_overlapping_sheets_need_review(self):
        rows = [["Region", "Revenue"], ["East", 19], ["West", 21]]
        for other in [rows + [["Grand Total", 40]], rows + [["East", "mistake"]]]:
            with self.subTest(last_row=other[-1]):
                self.write([other])
                self.assertEqual(self.discover()[0]["kind"], "ambiguous")
                self.write([other, SALES])
                self.assertEqual([s["kind"] for s in self.discover()], ["ambiguous"] * 2)

    def test_incompatible_currency_and_selection_cap(self):
        self.write([[["Date", "Revenue (EUR)"], ["2026-01-01", 3]],
                    [["Carrier", "DeliveryCost (USD)"], ["Air", 5]]])
        self.assertEqual([s["kind"] for s in self.discover()], ["ambiguous"] * 2)
        self.write([SALES] * 8 + [CARRIER])
        self.assertEqual([s["kind"] for s in self.discover()], ["ambiguous"] * 9)

    def test_shared_strings_with_bad_neighbor(self):
        sheet = """<worksheet><sheetData>
        <row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
        <row r="2"><c r="A2"><v>45390</v></c><c r="B2"><v>10</v></c></row>
        </sheetData></worksheet>"""
        self.write([[], [], [], CARRIER], **{
            "xl/sharedStrings.xml": "<sst><si><t>Date</t></si><si><r><t>Reve</t></r><r><t>nue</t></r></si></sst>",
            "xl/worksheets/t1.xml": sheet,
            "xl/worksheets/t2.xml": sheet.replace("<v>0</v>", "<v>999999</v>"),
            "xl/worksheets/t3.xml": '<!DOCTYPE x [<!ENTITY x "bad">]><worksheet/>',
        })
        self.assertEqual([s["kind"] for s in self.discover()],
                         ["recommended", "unknown", "unknown", "recommended"])

    def test_preview_does_not_seek_past_byte_cap_or_trust_cached_formulas(self):
        body = """<sheetData>
        <row r="1"><c r="A1" t="str"><v>Date</v></c><c r="B1" t="str"><v>Sales</v></c></row>
        <row r="2"><c r="A2"><v>45390</v></c><c r="B2"><v>20</v></c></row>
        </sheetData>"""
        self.write([[], []], **{
            "xl/worksheets/t1.xml": "<worksheet>" + " " * (256 * 1024) + body + "</worksheet>",
            "xl/worksheets/t2.xml": "<worksheet>" + body.replace("<v>20", "<f>10+10</f><v>20") + "</worksheet>",
        })
        self.assertEqual([s["kind"] for s in self.discover()], ["unknown", "ambiguous"])
