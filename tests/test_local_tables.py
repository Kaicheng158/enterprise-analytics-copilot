"""Independent generated cases for the bounded local engine."""

import csv
import random
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from backend.local_tables.engine import analyze
from backend.local_tables.plan import answer
from backend.local_tables.reader import Stop, catalog


def ignore(*_):
    pass


class LocalTableTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "source.csv"

    def run_case(self, rows):
        with self.path.open("w", newline="") as out:
            csv.writer(out).writerows(rows)
        return analyze(self.path, [0], ignore)

    def test_unseen_permutations_and_ties(self):
        rng = random.Random(8314)
        for _ in range(5):
            order = rng.sample(range(4), 4)
            values = [rng.randrange(2, 50) for _ in range(200)]
            source = [["Month", "Region", "Revenue", "Note"]] + [
                ["2025-02-01", region, str(x), "untrusted"] for region in ("A", "B") for x in values
            ]
            result = self.run_case([[row[i] for i in order] for row in source])
            panels = answer(result, "region")["panels"]
            self.assertEqual([float(p[1]) for p in panels[0]["rows"]], [sum(values)] * 2)
            self.assertEqual(result["rows"], 400)
            self.assertEqual(answer(result, "more", "region")["panels"], panels)

    def test_wrong_measure_and_unsupported(self):
        for name in (
            "Revenue (%)",
            "Sales %",
            "Sales Quantity",
            "利润",
            "Operating cost",
            "Unit price",
            "Return rate",
        ):
            with self.subTest(name=name), self.assertRaises(Stop):
                self.run_case([["Date", name], ["2025-01-01", "90"]])
        data = self.run_case([["Date", "sales"], ["2025-01-01", "90"]])
        for q in (
            "profit",
            "退货率",
            "growth 2020",
            "sales excluding tax",
            "customer sales",
            "forecast",
        ):
            with self.subTest(q=q), self.assertRaises(Stop):
                answer(data, q)

    def test_overwide_and_bad_last_row(self):
        for rows in [
            [["Date", "Revenue"] + [""] * 63, ["2025-01-01", "1"]],
            [["Date", "Sales"]] + [["2024-11-01", "3"]] * 5200 + [["2024-12-01", "bad"]],
        ]:
            with self.assertRaises(Stop):
                self.run_case(rows)

    def test_ambiguous(self):
        with self.assertRaises(Stop):
            self.run_case([["Date", "Sales", "Revenue"], ["2025-01-01", "1", "2"]])

    def test_order_distribution(self):
        result = self.run_case(
            [
                ["Date", "Invoice", "Qty", "Price"],
                ["2024-01-01", "01", 1, 6],
                ["2024-01-01", "01", 1, 4],
                ["2024-01-01", "02", -1, 2],
            ]
        )
        panel = answer(result, "订单件数分布")["panels"][0]
        self.assertEqual(panel["metric"], "orders")
        self.assertEqual(panel["rows"][0][:2], ["5", "1.00"])

    def test_unsafe_container(self):
        book = self.path.with_suffix(".xlsx")
        for key, b in [
            ("xl/vbaProject.bin", "x"),
            ("../sheet.xml", "x"),
            ("a.rels", '<r><Relationship Target="x" TargetMode="External"/></r>'),
            ("a.rels", "<!DOCTYPE doc><doc/>"),
        ]:
            with ZipFile(book, "w") as z:
                z.writestr(key, b)
            with self.assertRaises(Stop):
                catalog(book)
