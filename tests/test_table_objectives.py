"""Objective contracts for an additional development set. No file or project matching."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables.engine import analyze
from backend.local_tables.brief import investigate_brief
from scripts.verify_table_brief import inputs

CASES = [
    [
        "How did sales and profit change year over year?",
        "Compare list price and actual selling price",
        "Break down costs by component",
        "Analyze quantity drivers and recommend actions"
    ],
    [
        "Forecast GMV for 2019-2021 using several methods",
        "Describe customers by order frequency",
        "Sales by market and returns",
        "Compare product trends",
        "Calculate average order value"
    ],
    [
        "Compare ages by loyalty level",
        "Product sales, prices and ratings",
        "Analyze regional sales and category mix",
        "Recommend actions and show counterexamples"
    ],
    [
        "Compare origins and destinations by transport mode",
        "Compare seasonal storage costs and utilization",
        "Compare Prime vs non-Prime delivery cost and duration",
        "Evaluate carriers by cost, duration and satisfaction"
    ]
]


REQUIRED = [
    ["sales_delta.bridge profit_delta.bridge", "real_price.month list_price.month",
     "expense_1.month", "modeled_units.month residual.month profit.item"],
    ["mae_gross.method projection_damped_gross.future", "per_buyer.frequency",
     "returns.group net.group", "net.month", "basket.band basket.population"],
    ["people.age_segment", "sales.item list_price.item score.item",
     "sales.group sales.category", "score.category sales.category"],
    ["inbound.route unit_inbound.route", "storage.season util.season",
     "duration.service mean_delivery.service", "mean_delivery.carrier duration.carrier score.carrier"],
]


class ObjectiveTests(TestCase):
    def test_coverage(self):
        with TemporaryDirectory() as d:
            for i, (p, idx, goals, *_) in enumerate(inputs(Path(d))):
                data = analyze(p, idx or [0], lambda *a: None)
                for j, text in enumerate(CASES[i]):
                    with self.subTest(group=i, index=j):
                        task = f"1. {text}\n2. {goals[0]}"
                        first = investigate_brief(data, task)["sections"][0]
                        self.assertFalse(first["missing"])
                        panels = first["report"]["panels"] + (
                            first["extra"]["report"]["panels"] if first["extra"] else [])
                        keys = {p["metric"]+"."+p["by"] for p in panels}
                        self.assertLessEqual(set(REQUIRED[i][j].split()), keys)
                        if (i, j) == (1, 0):
                            methods = next(p for p in panels if p["metric"]=="mae_gross")
                            self.assertEqual(len(methods["rows"]), 4)
                        if (i, j) == (1, 3):
                            self.assertTrue(any(p.get("series")=="item" for p in panels))
                        if (i, j) == (2, 2):
                            self.assertTrue(any(p.get("series")=="mix" for p in panels))

    def test_unsupported_restrictions_and_missing_fields(self):
        from backend.local_tables.reader import Stop
        with TemporaryDirectory() as d:
            for i, (p, idx, goals, *_) in enumerate(inputs(Path(d))):
                data = analyze(p, idx or [0], lambda *a: None)
                questions = [
                    ("Only South quantity drivers", "2021 list price vs selling price"),
                    ("Forecast GMV for 2018-2020 using multiple methods", "2017 average order value"),
                    ("Compare ages by loyalty level in South", "Analyze customer debt by age"),
                    ("Carrier duration excluding late orders", "Prime distance in km"),
                ][i]
                for q in questions:
                    with self.subTest(i=i, q=q), self.assertRaises(Stop):
                        investigate_brief(data, q)
                if i == 2:
                    with self.assertRaises(Stop):
                        investigate_brief(data, "Break down costs by component")
                    for panel in data["panels"]:
                        if panel["by"] == "category":
                            panel["rows"] = panel["rows"][:1]
                    # A separate membership contrast is still supported.
                    contrast = investigate_brief(data, "Recommend actions and show counterexamples")
                    self.assertTrue(any(p["by"] == "segment" and len(p["rows"]) > 1
                                        for p in contrast["panels"]))
                    for panel in data["panels"]:
                        if panel["by"] == "segment":
                            panel["rows"] = panel["rows"][:1]
                    with self.assertRaises(Stop):
                        investigate_brief(data, "Recommend actions and show counterexamples")

    def test_unit_weighted_basket_and_sentence_chain(self):
        from backend.local_tables.engine import Analysis
        a = Analysis()
        for j, units in enumerate((1, 1, 6)):
            a.consume(dict(date="2017-02-01", units=str(units), price="3", order=str(j)))
        r = dict(a.finish(), currency="EUR")
        ask = investigate_brief(r, "Calculate average order value")
        self.assertEqual(ask["panels"][0]["rows"][0][1:3], ["8.00", 3])
        grouped = investigate_brief(r, "Calculate average order value. Show sales.")
        self.assertEqual(len(grouped["sections"]), 2)
