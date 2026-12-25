"""Public, synthetic regressions for pricing grains and metric completeness."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import engine, quality
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook


PRICE = ["Date", "Product", "Quantity", "ListPrice", "Discount"]
A = ["2025-01-01", "A", 10, 20, 0]
B = ["2025-01-01", "B", 5, 20, 0]
DRIVER = ["Date", "Product", "Quantity", "Users", "ConversionRate", "Frequency", "UnitsPerOrder"]


def panel(result, metric, by="item"):
    return next(p for p in result["panels"] if p["metric"] == metric and p["by"] == by)


class PricingContractTests(TestCase):
    def load(self, columns, rows, kind="csv", drivers=None):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ("synthetic." + kind)
            data = [PRICE + columns, *rows]
            if kind == "csv":
                with path.open("w", newline="", encoding="utf-8") as stream:
                    csv.writer(stream).writerows(data)
            else:
                sheets = [data] + ([[DRIVER, *drivers]] if drivers else [])
                workbook(path, sheets)
            selected = [0, 1] if drivers else [0]
            self.profile = quality.scan(path, selected, lambda *_: None)
            return engine.analyze(path, selected, lambda *_: None,
                                  row_filter=lambda rs, i: quality.filtered(rs, i, []))

    def test_cost_units_reconcile_to_all_views(self):
        for kind in ("csv", "xlsx"):
            for cols, values, cost, profit in (
                (["MaterialCost"], [12], "120.00", "80.00"),
                (["UnitCost"], [12], "120.00", "80.00"),
                (["TotalCost"], [120], "120.00", "80.00"),
                (["MaterialCost", "OrderFee"], [12, 10], "130.00", "70.00"),
            ):
                with self.subTest(kind=kind, cols=cols):
                    result = self.load(cols, [A + values], kind)
                    for dim in ("month", "year", "item"):
                        self.assertEqual(panel(result, "cost", dim)["value"], cost)
                        self.assertEqual(panel(result, "profit", dim)["value"], profit)
                    self.assertEqual(next(p for p in result["series"] if p["metric"] == "profit")["value"], profit)
                    self.assertEqual(engine.display(result["cells"][0][2]["profit"]), profit)
                    if "OrderFee" in cols:
                        self.assertEqual(panel(result, "expense_2")["value"], "10.00")
                        self.assertEqual(panel(result, "unit_cost")["value"], "13.00")
                        self.assertEqual(panel(result, "margin_pct")["value"], "35.00")

    def test_overlapping_or_unknown_costs_never_silently_compound(self):
        for names in (["MaterialCost", "TotalCost"], ["UnitCost", "MaterialCost"],
                      ["TotalCost", "OrderFee"], ["MaterialCost", "Material Cost"],
                      ["HandlingFee"], ["Cost"], ["CostPerBox"]):
            with self.subTest(cols=names), self.assertRaisesRegex(Stop, "^cost_basis$"):
                self.load(names, [A + [12] * len(names)])

    def test_cost_aliases_cannot_override_currency_or_hide_an_unknown_basis(self):
        for field in ("UnitCost", "MaterialCostPerUnit", "RefundAmount", "整单费用", "单件材料成本"):
            with self.subTest(field=field), self.assertRaisesRegex(Stop, "^currency$"):
                engine.schema(["ListPrice (USD)", field + " (EUR)"])
        self.assertEqual(engine.schema(["ListPrice", "Feedback", "Coffee notes"])[0], {"list": 0})
        with self.assertRaisesRegex(Stop, "^cost_basis$"):
            engine.schema(["ListPrice", "MaterialCost (%)"])

    def test_order_fee_cannot_be_repeated_or_implicitly_allocated(self):
        cols = ["MaterialCost", "OrderFee", "OrderID"]
        for rows in ([A + [12, 10, "X"], B + [10, 10, "X"]], [A + [12, 10, ""]]):
            with self.assertRaisesRegex(Stop, "^order_grain$"):
                self.load(cols, rows)

    def test_refund_preserves_old_measure_and_flags_unresolved_basis(self):
        for kind in ("csv", "xlsx"):
            result = self.load(["MaterialCost", "RefundAmount"], [A + [12, 100], B + [10, 0]], kind)
            self.assertEqual(panel(result, "profit")["rows"][0][1], "80.00")
            self.assertIn("refund_basis", result["issues"])
            self.assertFalse(any(p["metric"] == "contribution" for p in result["panels"]))

    def test_daily_records_accumulate_and_compare_exact_keys(self):
        rows = [A + [12], ["2025-01-08", "A", 11, 20, 0, 12]]
        drivers = [r[:3] + [r[2], 1, 1, 1] for r in rows]
        result = self.load(["MaterialCost"], rows, "xlsx", drivers)
        self.assertEqual(result["links"], 2)
        self.assertEqual(panel(result, "units", "month")["value"], "21.00")
        self.assertEqual(panel(result, "profit", "month")["value"], "168.00")
        self.assertEqual(panel(result, "profit")["rows"][0][2], 2)
        self.assertTrue(result["item_dates_aligned"])
        drivers[1][0] = "2025-01-09"
        with self.assertRaisesRegex(Stop, "^mismatch$"):
            self.load(["MaterialCost"], rows, "xlsx", drivers)

    def test_annual_bridge_accumulates_same_month_daily_rows(self):
        rows = [[f"{year}-{month:02}-{day:02}", "A", q, 20, 0, 12]
                for year, q in ((2024, 1), (2025, 2))
                for month in range(1, 13) for day in (1, 8)]
        result = self.load(["MaterialCost"], rows)
        self.assertEqual(panel(result, "profit_delta", "bridge")["value"], "192.00")

    def test_duplicate_day_or_record_id_still_stops(self):
        with self.assertRaisesRegex(Stop, "^duplicate$"):
            self.load(["MaterialCost"], [A + [12], A + [15]])
        for rows in ([A + [12, "R"], B + [10, "R"]], [A + [12, ""]]):
            with self.assertRaisesRegex(Stop, "^record_grain$"):
                self.load(["MaterialCost", "RecordID"], rows)

    def test_equal_counts_are_not_equal_coverage(self):
        for day in ("2025-01-02", "2025-02-01"):
            result = self.load(["MaterialCost"], [A + [12], [day] + B[1:] + [10]])
            self.assertFalse(result["item_dates_aligned"])

    def test_incomplete_cost_keeps_volume_and_withholds_partial_profit(self):
        for kind in ("csv", "xlsx"):
            c = ["2025-01-01", "C", 20, 20, 0, ""]
            c2 = ["2025-01-08", "C", 5, 20, 0, 10]
            for rows in ([A + [12], c, c2], [c, c2, A + [12]], [c2, A + [12], c]):
                with self.subTest(kind=kind, rows=rows):
                    result = self.load(["MaterialCost"], rows, kind)
                    self.assertEqual(self.profile["incomplete"], 0)
                    self.assertEqual(self.profile["missingRows"], 1)
                    self.assertEqual(result["issues"]["incomplete_cost"], 1)
                    self.assertEqual(panel(result, "units")["rows"][0][:2], ["C", "25.00"])
                    self.assertEqual(panel(result, "profit")["rows"], [["A", "80.00", 1, "80.00", None]])
                    self.assertIsNone(panel(result, "profit")["value"])
                    self.assertFalse(any(p["metric"] == "profit" and p["by"] != "item"
                                         for p in result["panels"]))
                    self.assertFalse(any(p["metric"] == "profit" and p["label"] == "C"
                                         for p in result["series"]))
                    self.assertFalse(any("profit" in row[2] for row in result["cells"]))

    def test_zero_units_do_not_erase_line_cost_or_make_a_unit_rate(self):
        result = self.load(["TotalCost"], [["2025-01-01", "A", 0, 20, 0, 10]])
        self.assertEqual(panel(result, "profit")["value"], "-10.00")
        self.assertIsNone(panel(result, "unit_cost")["value"])

    def test_unmapped_charges_do_not_disappear_or_become_unit_costs(self):
        from tests.test_ranking_integrity import compare, slide, words

        for fmt in ("csv", "xlsx"):
            for name in ("OrderCharge", "OrderCharges", "OrderFeeInclTax", "订单费", "平台佣金",
                         "交易佣金", "物流费", "Shipping", "Freight", "Commission (USD)"):
                with self.subTest(fmt=fmt, field=name):
                    r = self.load(["MaterialCost", name], [A + [12, 100], B + [10, 0]], fmt)
                    self.assertEqual(r["issues"]["charge_basis"], 2)
                    self.assertFalse(any(p["metric"] in {"cost", "profit", "margin_pct", "unit_cost"}
                                         for p in r["panels"] + r["series"]))
                    self.assertEqual(panel(r, "units")["value"], "15.00")
                    with self.assertRaisesRegex(Stop, "^charge_basis$"):
                        compare(r, metric="profit")
                    report = compare(r)
                    self.assertNotIn("试点", words(report, 1))
                    self.assertIn("费用", words(report, 1))
                    self.assertIn("withheld", slide(report))
            with self.assertRaisesRegex(Stop, "^currency$"):
                self.load(["MaterialCost (USD)", "Commission (EUR)"], [A + [12, 100]], fmt)
            with self.assertRaisesRegex(Stop, "^cost_basis$"):
                self.load(["TotalCost", "平台佣金"], [A + [120, 100]], fmt)
            clean = self.load(["MaterialCost", "Shipping Method", "Feedback"],
                              [A + [12, "truck", "great"]], fmt)
            self.assertEqual(panel(clean, "profit")["value"], "80.00")

    def test_order_number_aliases_and_confusable_keys(self):
        from tests.test_ranking_integrity import RankingIntegrity, HEADER

        case = RankingIntegrity()
        self.addCleanup(case.doCleanups)
        for fmt in ("csv", "xlsx"):
            for field in ("Order #", "OrderCode", "OrderRef", "订单代码", "订单流水号", "订单序号"):
                for second in ("X", "Ｘ"):
                    with self.subTest(fmt=fmt, field=field, second=second):
                        rows = [A + [12, 10, "X"], B + [10, 10, second]]
                        with self.assertRaisesRegex(Stop, "^order_grain$"):
                            self.load(["MaterialCost", "OrderFee", field], rows, fmt)
                        data = case.prepared(rows, header=HEADER + ["OrderFee", field], ext=fmt)
                        case.assert_fee_hold(data, "order_grain")

    def test_order_fee_is_not_the_entire_cost_and_returns_are_not_ignored(self):
        from tests.test_ranking_integrity import compare, words

        for fmt in ("csv", "xlsx"):
            fees = self.load(["OrderFee"], [A + [10], B + [10]], fmt)
            self.assertEqual(fees["issues"]["incomplete_cost"], 2)
            self.assertEqual(panel(fees, "units")["value"], "15.00")
            self.assertFalse(any(p["metric"] == "profit" for p in fees["panels"]))
            self.assertNotIn("试点", words(compare(fees), 1))
            for field in ("退货金额", "退单金额", "Returns", "SalesReturns", "Sales Return Amount"):
                with self.subTest(fmt=fmt, field=field):
                    r = self.load(["MaterialCost", field], [A + [12, 150], B + [10, 0]], fmt)
                    self.assertEqual(r["issues"]["refund_basis"], 2)
                    self.assertEqual(panel(r, "profit")["value"], "130.00")
                    self.assertNotIn("试点", words(compare(r), 1))
