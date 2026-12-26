"""Public synthetic development inputs for weekly header selection. No trained private examples."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables.reader import ExcelDate, Stop
from backend.local_tables.weekly import HEADERS
from backend.local_tables.weekly_mapping import _sheet, discover
from scripts.verify_table_brief import workbook


class WeeklyMappingTest(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.row = ["r1", "2026-01-05", "example", "10", "200", "0", "120", "AUD", ""]

    def book(self, *sheets):
        path = self.base / "test.xlsx"
        workbook(path, sheets)
        return path

    def flat(self, *rows):
        path = self.base / "test.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(rows)
        return path

    def test_standard_and_bilingual_titles_preserve_physical_positions(self):
        for path in self.flat(HEADERS, self.row), self.book([HEADERS, self.row]):
            result = discover(path)
            self.assertEqual(result["selected"], 0)
            self.assertEqual(result["sheets"][0]["suggested"], list(range(9)))
        names = [" 记录编号 ", "日期", "商品名称", "发货件数", "销售金额", "退款金额",
                 "净变动成本", "币种", "补货截止时间"]
        sequence = [3, 0, 1, 7, 8, 5, 2, 6, 4]
        titles = ["", "备注"] + [names[j] for j in sequence]
        data = ["", "secret field"] + [self.row[j] for j in sequence]
        path = self.book([["Notes"], ["unrelated"]], [["Heading"], [], titles, data])
        result = discover(path)
        self.assertEqual(result["selected"], 1)
        sheet, = result["sheets"]
        self.assertEqual(sheet["header"], 3)
        self.assertEqual(sheet["columns"], titles)
        self.assertEqual(sheet["suggested"], [sequence.index(i)+2 for i in range(9)])
        self.assertEqual(sheet["ambiguous"], [])
        for value in ("secret field", "example", "2026-01-05"):
            self.assertNotIn(value, str(result))

    def test_duplicates_and_uncertain_sales_do_not_autoselect(self):
        fields = ["商品名称", "日期", "GMV", "净变动成本", "发货件数", "退款金额", "销售金额", "币种", "备注"]
        rows = ["A", "2026-01-01", 200, 100, 10, 70, 130, "AUD", ""]
        sheet, = discover(self.book([fields, rows]))["sheets"]
        self.assertEqual(sheet["suggested"], [None, 1, 0, 4, None, 5, 3, 7, None])
        self.assertEqual(sheet["ambiguous"], [4])
        self.assertEqual(sheet["candidates"][4], [2, 6])
        for extra in ("SalesAmount", "Sales Amount", "Revenue", "Net Sales", "Gross Sales"):
            with self.subTest(extra=extra):
                sheet, = discover(self.flat(HEADERS+[extra], self.row+["10"]))["sheets"]
                self.assertIsNone(sheet["suggested"][4])
                self.assertEqual(sheet["candidates"][4], [4, 9])

    def test_amount_abstention_and_fuzzy_hints(self):
        for name in ("SalesAmnt", "Revenue", "今日销售金额", "Net Sales", "GMV"):
            cols = HEADERS.copy()
            cols[4] = name
            sheet, = discover(self.flat(cols, self.row))["sheets"]
            self.assertIsNone(sheet["suggested"][4])
            self.assertIn(4, sheet["ambiguous"])
            self.assertEqual(sheet["candidates"][4], [4])
        for name in ("NetVariableCostPerEach", "单价", "SalesQuantity", "NetVariableCost%"):
            cols = HEADERS.copy()
            cols[6] = name
            sheet, = discover(self.flat(cols, self.row))["sheets"]
            self.assertIsNone(sheet["suggested"][6])
            self.assertEqual(sheet["candidates"][6], [])
            self.assertEqual(sheet["candidates"][4], [4])
        for name in ("Cost", "VariableCost", "总成本", "Total Cost", "UnitCost", "Unit Net Variable Cost",
                     "单件变动成本", "单位净变动成本"):
            cols = HEADERS.copy()
            cols[6] = name
            sheet, = discover(self.flat(cols, self.row))["sheets"]
            self.assertIsNone(sheet["suggested"][6])
            self.assertIn(6, sheet["ambiguous"])

    def test_shape_check_can_downgrade_but_not_impute(self):
        other = [*self.row]
        other[3:7] = ["invalid", "10", "", ExcelDate("46027")]
        rows = iter([(1, HEADERS, set()), (2, self.row, set()), (3, other, {4})])
        sheet = _sheet(0, "Data", rows, True)
        self.assertEqual(sheet["ambiguous"], [0, 3, 4, 6])
        self.assertEqual(sheet["suggested"], [None, 1, 2, None, None, 5, None, 7, 8])

    def test_more_than_one_candidate_requires_user_choice_even_with_different_scores(self):
        a = [HEADERS, self.row]
        path = self.book([["notes"]], [HEADERS[:5], self.row[:5]], a)
        result = discover(path)
        self.assertIsNone(result["selected"])
        self.assertEqual([sheet["index"] for sheet in result["sheets"]], [2, 1])
        self.assertGreater(result["sheets"][0]["score"], result["sheets"][1]["score"])

    def test_limits_and_nonheaders(self):
        path = self.flat(*([[]]*19), HEADERS, self.row)
        self.assertEqual(discover(path)["sheets"][0]["header"], 20)
        for path in (self.flat(*([[]]*20), HEADERS, self.row), self.book([HEADERS])):
            with self.assertRaisesRegex(Stop, "^schema$"):
                discover(path)
        with self.assertRaisesRegex(Stop, "^schema$"):
            discover(self.flat(["memo", "phone", "address"], ["private"]*3))
        with self.assertRaisesRegex(Stop, "^limit$"):
            discover(self.flat(HEADERS + [""]*56, self.row))
        with self.assertRaisesRegex(Stop, "^limit$"):
            discover(self.book(*([[HEADERS, self.row]]*9)))

    def test_mapped_date_text_is_preserved_and_unused_notes_are_not_exported(self):
        from backend.local_tables.weekly import read
        selection = dict(sheet=0, header=1, cols=list(range(9)), currency=None, costMode="line")
        for day in ("2026/1/5", "2026-1-05", "2026-01-05"):
            values = list(self.row)
            values[1] = day
            path = self.flat(HEADERS+["Notes"], values+["unused"*50])
            rows, _, _, scope = read(path, selection)
            self.assertEqual(scope["start"], "2026-01-05")
            self.assertEqual(rows[0].raw, values)
        values[1] = "05/01/2026"
        with self.assertRaisesRegex(Stop, "date"):
            read(self.flat(HEADERS, values), selection)

    def test_unrelated_checkbox_is_skipped_but_never_read_as_cost(self):
        from backend.local_tables.weekly import read
        from tests.test_weekly_revisions import set_format
        path = self.book([HEADERS+["Flag"], self.row+["1"]])
        set_format(path, "J2", 0, "0", "b")
        selection = dict(sheet=0, header=1, cols=list(range(9)), currency=None, costMode="line")
        self.assertEqual(read(path, selection)[0][0].cost, 12000)
        selection["cols"][6] = 9
        with self.assertRaisesRegex(Stop, "boolean"):
            read(path, selection)

    def test_reject_mapping_pointing_at_data_instead_of_discovered_header(self):
        from backend.local_tables.weekly import read
        path = self.flat(HEADERS, self.row, self.row)
        with self.assertRaisesRegex(Stop, "schema"):
            read(path, dict(sheet=0, header=2, cols=list(range(9)), currency=None, costMode="line"))
