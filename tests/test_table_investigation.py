"""Fresh synthetic checks. Expected cells do not come from the product."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.local_tables.engine import analyze
from backend.local_tables.plan import answer
from backend.local_tables.reader import Stop


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.source = Path(self.temp.name) / "s.csv"
        self.rows = """Region,Date,Revenue
West,2024-12-01,2
West,2025-01-15,50
West,2025-02-06,15
East,2024-12-01,1
East,2025-01-26,200
East,2025-02-21,190
北区,2024-12-01,13
北区,2025-01-16,100
北区,2025-02-03,65
"""
        self.result = self.build(self.rows)

    def build(self, rows):
        self.source.write_text(rows)
        return analyze(self.source, [0], lambda *_: None)

    def ask(self, q, previous=None):
        return answer(self.result, q, previous and previous["context"])

    def points(self, reply):
        self.assertEqual(len(reply["panels"]), 1)
        return [r[:2] for r in reply["panels"][0]["rows"]]

    def test_filter(self):
        self.assertEqual(
            self.points(self.ask("West revenue")),
            [["2024-12", "2.00"], ["2025-01", "50.00"], ["2025-02", "15.00"]],
        )

    def test_decline(self):
        r = self.ask("Which region had the largest revenue decline?")
        self.assertEqual(self.points(r), [["West", "-35.00"], ["北区", "-35.00"], ["East", "-10.00"]])
        self.assertEqual(r["leaders"], ["West", "北区"])

    def test_rate(self):
        self.assertEqual(self.ask("哪个地区销售额下降百分比最大")["leaders"], ["West"])

    def test_filter_period(self):
        self.assertEqual(self.points(self.ask("2025年2月北区销售额")), [["2025-02", "65.00"]])

    def test_date_range(self):
        self.assertEqual(
            self.points(self.ask("January 2025 to February 2025 revenue")),
            [["2025-01", "350.00"], ["2025-02", "270.00"]],
        )

    def test_followup(self):
        first = self.ask("West revenue in 2025")
        second = self.ask("What about East?", first)
        self.assertEqual(self.points(second), [["2025-01", "200.00"], ["2025-02", "190.00"]])
        self.assertEqual(self.points(self.ask("那2月呢？", second)), [["2025-02", "190.00"]])
        self.assertEqual(self.points(self.ask("所有地区呢", second))[0], ["East", "390.00"])

    def test_drill(self):
        a = self.ask("销售趋势")
        b = self.ask("哪个地区下降最多？", a)
        self.assertEqual(
            self.points(self.ask("West呢？", b)), [["2025-01", "50.00"], ["2025-02", "15.00"]]
        )

    def test_unknown(self):
        for q in (
            "South revenue",
            "exclude East revenue",
            "West revenue excluding refunds",
            "2025-02-01 West sales",
            "West revenue and profit",
            "East and West sales",
            "2023 West sales",
            "West average revenue",
            "West revenue top 1",
            "Sales in Europe",
            "2025-01 sales greater than 2",
            "West revenue excluding 北区",
            "West revenue by SKU",
            "revenue for 新区",
        ):
            with self.subTest(q=q), self.assertRaises(Stop):
                self.ask(q)

    def test_gap(self):
        self.result = self.build(self.rows.replace("East,2025-01-26,200\n", ""))
        with self.assertRaises(Stop):
            self.ask("哪个地区下降最多")

    def test_no_decline(self):
        self.assertEqual(self.ask("2024-12 to 2025-01 which region declined most?")["leaders"], [])

    def test_one_period(self):
        self.assertEqual(
            self.points(self.ask("2025-02 regional revenue")),
            [["East", "190.00"], ["北区", "65.00"], ["West", "15.00"]],
        )

    def test_reason_and_latest(self):
        totals = self.ask("Revenue over the last two months")
        self.assertEqual(self.ask("为什么下降", totals)["netChange"], "-80.00")
        self.assertEqual(self.points(self.ask("West revenue last month")), [["2025-02", "15.00"]])

    def test_correct(self):
        a = self.ask("2025年北区销售额")
        self.assertEqual(self.points(self.ask("改成2024年", a)), [["2024-12", "13.00"]])

    def test_variant(self):
        self.result = self.build(
            self.rows.replace("West", "Lake View").replace("北区", "岭南").replace(",15\n", ",14\n")
        )
        self.assertEqual(self.ask("地区销售额下降最多")["leaders"], ["Lake View"])
        self.assertEqual(
            self.points(self.ask("Lake View revenue in February 2025")), [["2025-02", "14.00"]]
        )
