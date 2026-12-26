"""Independent synthetic checks of Studio decisions. Public development cases only."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import decision, decision_scope, engine
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook


HEADER = ["Date", "Product", "Quantity", "ListPrice", "Discount", "MaterialCost"]
ROWS = [[f"{year}-{month:02}-17", item, qty + (5 if item == "SeaGlass" and month == 3 else 0), price, 0, cost]
        for year in (2022, 2023) for month in range(1, 13)
        for item, qty, price, cost in (("SeaGlass", 17, 8, 11), ("Zinc", 9, 24, 12), ("Tartan", 6, 10, 3))]


class IndependentProductTests(TestCase):
    def fixture(self, ext, rows=ROWS, header=HEADER, *, unallocated=False):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        path = Path(root.name) / ("prices." + ext)
        if ext == "csv":
            with path.open("w", newline="", encoding="utf-8") as output:
                csv.writer(output).writerows([header, *rows])
        else:
            workbook(path, [[header, *rows]])
        if unallocated:
            with self.assertRaisesRegex(Stop, "order_grain"):
                engine.analyze(path, [0], lambda *_: None)
        result = engine.analyze(path, [0], lambda *_: None, withhold_order_fees=unallocated)

        def replay(rules):
            preparation = dict(sources=result["sources"], excluded=[])
            return decision_scope.recalculate(path, [0], preparation, rules)

        def ask(question, prior=None):
            return decision.local_report(result, question, prior, replay)

        return ask

    def test_distinguish_leaders_and_recheck_evidence(self):
        for ext in ("csv", "xlsx"):
            ask = self.fixture(ext)
            result = ask("哪个产品最受欢迎？越便宜的产品销量越高吗？跟季节有关吗？")
            self.assertIn("SeaGlass (418.00)", result["insights"][0][0])
            price, season = result["inquiry"]
            self.assertIn("higher sales volume in 2 and lower volume in 1", price[0])
            self.assertIn("Tartan at 10.00 with 144.00 units, below Zinc at 24.00 with 216.00 units", price[0])
            self.assertIn("month 3 every year (37.00 in 2023-03)", season[0])
            narrowed = ask("只看2023年", result)
            self.assertEqual(narrowed["rows"], 36)
            self.assertIn("两个完整自然年", narrowed["inquiry"][1][1])
            for q in ("它亏钱吗？", "Is it profitable?", "What is its profit?"):
                with self.subTest(ext=ext, q=q):
                    answer = ask(q, narrowed)
                    self.assertEqual(answer["rows"], 12)
                    self.assertEqual(answer["context"]["filters"]["item"], ["include", "SeaGlass"])
                    self.assertIn("-627.00", answer["insights"][0][0])
            for prior in (None, narrowed):
                for q in ("What is the profit for product Quartz?", "Is product Quartz profitable?"):
                    with self.subTest(ext=ext, followup=bool(prior), q=q), self.assertRaisesRegex(Stop, "live_filter"):
                        ask(q, prior)
            self.assertIn("Zinc recorded 2592.00", ask("Is product Zinc profitable?")["insights"][0][0])
            tied = self.fixture(ext, [row[:2] + [5] + row[3:] for row in ROWS])
            first = tied("哪个商品销量最高？")
            with self.subTest(ext=ext, tied=True), self.assertRaisesRegex(Stop, "live_ambiguous"):
                tied("Is it profitable?", first)
            self.assertIn("1 of 3", tied("Is the best-selling product unprofitable?")["insights"][0][0])

    def test_distinct_goals_and_wrong_scope(self):
        for ext in ("csv", "xlsx"):
            ask = self.fixture(ext)
            for q, expected in (
                ("不是销量最高而是利润最高的商品", "Highest estimated profit · Zinc (2592.00)"),
                ("Which product has the highest profit, rather than the most units?", "Highest estimated profit · Zinc (2592.00)"),
                ("哪款产品折扣后销售额最高？", "Highest sales · Zinc (5184.00)"),
                ("哪款商品销量最低，是否亏损？", "none of 1"),
                ("Which product has the lowest sales volume? Is it losing money?", "Tartan (144.00 / 1008.00)"),
                ("哪个商品销量最高？它有亏损吗？", "SeaGlass (418.00 / -1254.00)"),
                ("Which product has the highest sales volume and is the most profitable?", "No product meets all criteria"),
                ("哪个产品销量最高且价格最低？", "Meets all criteria · SeaGlass"),
                ("Is the best-selling product unprofitable?", "1 of 1"),
                ("Which product has the highest volume but lowest price?", "Meets all criteria · SeaGlass"),
                ("Which product sells best and has the lowest profit?", "Meets all criteria · SeaGlass"),
                ("哪款产品卖得最好且利润最低？", "Meets all criteria · SeaGlass"),
                ("利润最高的商品是不是也卖得最好？", "No product meets all criteria"),
                ("Which product has the highest revenue and the highest profit?", "Meets all criteria · Zinc"),
            ):
                with self.subTest(ext=ext, q=q):
                    answer = ask(q)
                    lead = answer["insights"][0][0]
                    self.assertIn(expected, lead)
                    if "价格最低" in q or "lowest price" in q:
                        self.assertEqual(len(answer["inquiry"]), 1)
                    if "rather than" in q or "不是销量" in q:
                        self.assertEqual(answer["focus"]["metric"], "profit")
                        self.assertNotIn("criteria", lead)

    def test_ledger_and_missing_cost_boundaries(self):
        a = ["2022-01-17", "Pen", 10, 20, 0, 12]
        b = ["2022-01-17", "File", 5, 20, 0, 10]
        for ext in ("csv", "xlsx"):
            for columns, left, right, expected in ((["TotalCost"], [120], [50], 80),
                                                    (["MaterialCost", "OrderFee"], [12, 10], [10, 0], 70)):
                ask = self.fixture(ext, [a[:-1] + left, b[:-1] + right], HEADER[:-1] + columns)
                with self.subTest(ext=ext, columns=columns):
                    answer = ask("商品Pen的利润是多少？")
                    self.assertIn(f"Pen recorded {expected}.00", answer["insights"][0][0])
            for cols, left, right, issue in ((["OrderFees"], [100], [0], "order_fee_basis"),
                                             (["OrderFee", "OrderNo"], [10, "X"], [10, "X"], "order_grain")):
                ask = self.fixture(ext, [a + left, b + right], HEADER + cols, unallocated=issue == "order_grain")
                with self.subTest(ext=ext, issue=issue):
                    with self.assertRaisesRegex(Stop, issue):
                        ask("哪个商品利润最高？")
                    self.assertIn("Pen (10.00)", ask("哪个商品销量最高？")["insights"][0][0])
            ask = self.fixture(ext, [a + [150], b + [0]], HEADER + ["RefundAmount"])
            with self.assertRaisesRegex(Stop, "refund_basis"):
                ask("哪个商品净销售额最高？")
            ask = self.fixture(ext, [a[:-1] + [""], b])
            with self.assertRaisesRegex(Stop, "incomplete_cost"):
                ask("哪个商品利润最高？")
            self.assertIn("Pen (10.00)", ask("哪个商品销量最高？")["insights"][0][0])
