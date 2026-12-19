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

    def test_lineage_never_multiplies_parent_costs(self):
        from backend.local_tables.engine import Analysis

        a = Analysis()
        a.consume(dict(item="P", declared="8"))
        a.consume(dict(item="P", shipment="S", group="G", mode="Rail", inbound="15", units="3"))
        for i in range(2):
            a.consume(dict(item="P", group="G", shipment="S", stock=str(i), storage="5"))
        for i in range(3):
            a.consume(dict(item="P", group="G", stock="0", dispatch=str(i), carrier="A", delivery="4"))
        panels = {(p["metric"], p["by"]): p["value"] for p in a.finish()["panels"]}
        self.assertEqual(panels["linked_shipment", "mode"], "15.00")
        self.assertEqual(panels["linked_stock", "mode"], "10.00")
        self.assertEqual(panels["linked_dispatch", "mode"], "12.00")
        with self.assertRaises(Stop):
            a.consume(dict(item="P", group="G", shipment="S", stock="0", storage="4"))

    def test_forecast_uses_only_observed_days(self):
        from datetime import date, timedelta

        rows = [["Date", "Quantity", "Unit Price"]]
        for i in range(240):
            d = date(2023, 1, 1) + timedelta(days=i)
            if d.weekday() != 0:
                rows.append([d.isoformat(), 1, 7])
        data = self.run_case(rows)
        panels = {p["metric"]: p for p in answer(data, "forecast")["panels"]}
        self.assertEqual(len(panels["scenario_net"]["rows"]), 24)
        for _, v, n, *_ in panels["scenario_net"]["rows"]:
            self.assertEqual(float(v), n * 7)
            self.assertLess(n, 30)
        self.assertTrue(all(n == 72 and float(v) == 0 for _, v, n, *_ in panels["mae_net"]["rows"]))

    def test_buyer_denominator(self):
        result = self.run_case(
            [
                ["Date", "Customer ID", "Qty", "Price"],
                ["2024-01-01", "C", 1, 90],
                ["2024-01-01", "D", 1, 10],
                ["2024-01-03", "D", -1, 10],
            ]
        )
        panels = {p["metric"]: p["value"] for p in answer(result, "customers")["panels"]}
        self.assertEqual(panels["buyer_pct"], "50.00")
        self.assertEqual(panels["pooled_pct"], "10.00")
