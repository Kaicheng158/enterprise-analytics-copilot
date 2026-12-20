"""Synthetic amount and price evidence must not silently switch measures."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import csv

from backend.local_tables.engine import analyze
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook


# Values deliberately disagree with unit price times quantity.
REFUSE = (
    ("Revenue (USD thousands)",),
    ("Sales (EUR cents)",),
    ("销售额（万元）",),
    ("营业备注", "销售额（分）"),
    ("AUDRevenue",),
    ("Revenue (USD/EUR)",),
    ("USDRevenue", "Sales (CNY)"),
    ("Sales", "USDRevenue"),
    ("Revenue", "ListPrice"),
    ("Revenue (USD)", "MaterialCost (USD cents)"),
)
ACCEPT = (
    ("USDRevenue", "USD"),
    ("EURSalesAmount", "EUR"),
    ("CNY销售额", "CNY"),
    ("销售额（美元）", "USD"),
    ("Revenue (EUR)", "EUR"),
    ("Revenue", "¤"),
)


def source(path, extra):
    rows = [
        ["Date", "Quantity", "UnitPrice", *extra],
        ["2021-03-01", "2", "8", *(["13.25"] * len(extra))],
        ["2021-04-01", "3", "5", *(["11.50"] * len(extra))],
    ]
    if path.suffix == ".xlsx":
        workbook(path, [rows])
    else:
        with path.open("w", newline="", encoding="utf-8") as stream:
            csv.writer(stream).writerows(rows)
    return path


class TableAmountTests(TestCase):
    def load(self, fmt, extra):
        with TemporaryDirectory() as tmp:
            path = source(Path(tmp) / ("synthetic." + fmt), extra)
            return analyze(path, [0], lambda *_: None)

    def test_reject_substitution(self):
        for fmt in ("csv", "xlsx"):
            for i, extra in enumerate(REFUSE):
                with self.subTest(fmt=fmt, case=i):
                    with self.assertRaises(Stop) as cm:
                        self.load(fmt, extra)
                    self.assertIn(str(cm.exception), ("currency", "ambiguous", "schema"))

    def test_use_source_amount(self):
        for fmt in ("csv", "xlsx"):
            for i, (name, unit) in enumerate(ACCEPT):
                with self.subTest(fmt=fmt, case=i):
                    result = self.load(fmt, (name,))
                    self.assertEqual(result["sources"][0]["fields"].get("amount"), 3)
                    self.assertEqual(result["currency"], unit)
                    self.assertEqual(result["issues"]["price_gap"], 2)
                    months = [p for p in result["panels"] if p["metric"] == "sales" and p["by"] == "month"]
                    self.assertEqual([p["value"] for p in months], ["24.75"])

    def test_compact_price_and_cost_currency(self):
        from backend.local_tables.engine import schema

        for name in ("usdunitprice", "USDLISTPRICE", "USDmaterialcost", "ordERAmountusd"):
            with self.subTest(name=name):
                fields, currency = schema([name])
                self.assertEqual(list(fields.values()), [0])
                self.assertEqual(currency, "USD")
        for name in ("AUDmaterialcost", "JPYUNITPRICE", "CNYunitpriceEUR"):
            with self.subTest(name=name), self.assertRaises(Stop):
                schema([name])
        self.assertEqual(schema(["Note (EUR)", "Revenue"])[1], "¤")
        self.assertEqual(schema(["SalesCount", "Currency note USD", "Sales"])[1], "¤")
