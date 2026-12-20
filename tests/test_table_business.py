"""Business acceptance checks use only synthetic values."""

from decimal import Decimal
from unittest import TestCase

from backend.local_tables.engine import Analysis
from backend.local_tables.plan import answer
from backend.local_tables.reader import Stop


def sample():
    data = Analysis()
    for year in range(2023, 2025):
        for m in range(1, 13):
            for group, base, step in [("East", 70, -1), ("West", 10, 5)]:
                data.consume(
                    dict(
                        date=f"{year}-{m:02d}-01",
                        group=group,
                        amount=str(base + (year - 2023) * step + m),
                    )
                )
    return dict(data.finish(), currency="USD")


class TimeTests(TestCase):
    def setUp(self):
        self.result = sample()

    def ask(self, q, parent=None):
        return answer(self.result, q, parent and parent["context"])

    def test_yoy(self):
        r = self.ask("West revenue 2024 Q2 vs 2023 Q2")
        self.assertEqual(r["panels"][0]["rows"][0][1:5], ["15.00", 6, "45.00", "60.00"])

    def test_cross_language_repair(self):
        a = self.ask("2024年第一季度西部收入")
        self.assertEqual(a["panels"][0]["value"], "51.00")
        b = self.ask("What about East?", a)
        self.assertEqual(b["panels"][0]["value"], "213.00")
        c = self.ask("同比呢", b)
        self.assertEqual(c["netChange"], "-3.00")

    def test_direction(self):
        r = self.ask("2023年上半年比2024年上半年西部销售额变化")
        self.assertEqual(r["netChange"], "-30.00")

    def test_year(self):
        r = self.ask("2024年同比哪个地区收入下降最多")
        self.assertEqual(r["leaders"], ["East"])
        self.assertEqual(r["netChange"], "48.00")

    def test_quarter(self):
        self.assertEqual(self.ask("West revenue Q3 2024 vs Q2 2024")["netChange"], "9.00")

    def test_rate(self):
        a = self.ask("西区2024年1月同比增长率")
        self.assertEqual(a["panels"][0]["rows"][0][1], "45.45")

    def test_switch_preserves_pair(self):
        q = self.ask("West February 2024 vs January 2024 sales")
        self.assertEqual(self.ask("东部呢", q)["netChange"], "1.00")
        self.assertEqual(self.ask("2024年3月比2月收入")["netChange"], "2.00")
        self.assertEqual(self.ask("Q2 vs Q1 2024 revenue")["netChange"], "18.00")

    def test_conflicts(self):
        for q in [
            "West vs East revenue in 2024",
            "2024年第四季度同比环比销售额",
            "2024年2月比2023年西区销售",
            "2024 Q2 vs 2024 Q2 sales",
            "South 2024 revenue",
            "2024年第一季度除东区外销售额",
        ]:
            with self.subTest(q=q), self.assertRaises(Stop):
                self.ask(q)

    def test_gap(self):
        self.result["cells"] = [row for row in self.result["cells"] if row[:2] != ["2023-04", "East"]]
        with self.assertRaises(Stop):
            self.ask("East revenue 2024 Q2 vs 2023 Q2")
