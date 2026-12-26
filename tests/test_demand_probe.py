"""Public synthetic product evidence. No model, network or user data."""

import csv
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import engine
from backend.local_tables.demand_probe import probe
from scripts.verify_table_brief import workbook


HEADER = ["Date", "Product", "Quantity", "ListPrice", "Discount", "MaterialCost"]
SAMPLE = [
    ["2024-01-01", "A", 12, 10, 0, 1],
    ["2024-01-01", "B", 8, 40, "0.5", 1],
    ["2024-01-01", "C", 10, 30, 0, 1],
    ["2024-01-01", "D", 10, 10, 0, 1],
]


def analyze(rows, *, xlsx=False):
    with TemporaryDirectory() as folder:
        path = Path(folder) / ("prices.xlsx" if xlsx else "prices.csv")
        if xlsx:
            workbook(path, [[HEADER, *rows]])
        else:
            with path.open("w", newline="", encoding="utf-8") as out:
                csv.writer(out).writerows([HEADER, *rows])
        return engine.analyze(path, [0], lambda *_: None)


def history(peaks=(7, 7)):
    return [[f"{year}-{m:02}-01", item, base + (10 if peak == m else 0), price, 0, 1]
            for year, peak in enumerate(peaks, 2024) for m in range(1, 13)
            for item, base, price in (("A", 5, 20), ("B", 2, 25))]


def panel(data, metric, by="item"):
    return next(p for p in data["panels"] if (p["metric"], p["by"]) == (metric, by))


class DemandProbe(TestCase):
    def test_price_checks_all_pairs_by_label_including_ties_and_counterexample(self):
        # AB, AC, DB support the claim. BC contradicts it. AD same price, CD same volume.
        for xlsx in (True, False):
            data = analyze(SAMPLE, xlsx=xlsx)
            original = deepcopy(data)
            notes, panels = probe(data, "units", price=True, season=False)
            self.assertEqual(data, original)
            self.assertEqual(panels, [panel(data, "real_price")])
            self.assertEqual(len(notes), 1)
            en, zh = notes[0]
            for fragment in ("6 pairs", "higher sales volume in 3", "lower volume in 1", "1 tied on units",
                             "1 tied on price", "B", "20.00", "C", "30.00", "caus"):
                self.assertIn(fragment, en)
            for fragment in ("6 对", "销量更高 3", "更低 1", "同销量 1", "同价 1", "反例", "因果"):
                self.assertIn(fragment, zh)

    def test_weighted_selling_price_not_mean_or_list_price(self):
        rows = [["2024-01-01", "A", 1, 100, 0, 1], ["2024-02-01", "A", 9, 20, ".5", 1],
                ["2024-01-01", "B", 3, 25, 0, 1], ["2024-02-01", "B", 2, 25, 0, 1]]
        notes, panels = probe(analyze(rows), "units", price=True, season=False)
        self.assertIn("higher sales volume in 1", notes[0][0])
        self.assertEqual({r[0]: r[1] for r in panels[0]["rows"]}, {"A": "19.00", "B": "25.00"})

    def test_large_disjoint_top_ten_and_same_price(self):
        data = analyze([["2024-01-01", f"P{i}", i, 101-i, 0, 0] for i in range(1, 101)])
        self.assertEqual(len(panel(data, "units")["rows"]), 10)
        notes, panels = probe(data, "units", price=True, season=False)
        self.assertIn("higher sales volume in 4950", notes[0][0])
        self.assertEqual(len(panels[0]["rows"]), 100)
        del data["item_tail"]["real_price"]
        self.assertFalse(probe(data, "units", price=True, season=False)[1])
        tied = analyze([SAMPLE[0], SAMPLE[3]])
        notes, _ = probe(tied, "units", price=True, season=False)
        self.assertIn("同价", notes[0][1])
        self.assertNotIn("反例", notes[0][1])

    def test_200_product_boundary_and_fractional_units(self):
        data = analyze([["2024-01-01", f"P{i}", f"{i}.001", 200+i, 0, 0] for i in range(1, 201)])
        notes, extra = probe(data, "units", price=True, season=False)
        self.assertEqual(len(extra[0]["rows"]), 200)
        self.assertIn("lower volume in 19900", notes[0][0])
        self.assertIn("1.001", notes[0][0])
        self.assertLess(len(notes[0][0]), 600)
        for metric in ("units", "real_price"):
            panel(data, metric)["groups"] = 201
        notes, extra = probe(data, "units", price=True, season=False)
        self.assertFalse(extra)
        self.assertNotIn("19900", notes[0][0])

    def test_price_withheld_if_no_valid_denominator_or_corresponding_price(self):
        for index, value in ((0, "2024-02-01"), (2, 0), (2, -5)):
            rows = deepcopy(SAMPLE)
            rows[0][index] = value
            notes, extra = probe(analyze(rows), "units", price=True, season=False)
            self.assertEqual(extra, [])
            self.assertIn("价格", notes[0][1])
        for mutation in ("bad_weight", "missing_value", "missing_label", "duplicate_label", "gap", "single"):
            data = analyze(SAMPLE[:1] if mutation == "single" else SAMPLE)
            rows = panel(data, "real_price")["rows"]
            if mutation == "bad_weight":
                rows[0][4] = "999"
            if mutation == "missing_value":
                rows[0][1] = None
            if mutation == "missing_label":
                rows[0][0] = "Other"
            if mutation == "duplicate_label":
                rows[0][0] = rows[1][0]
            if mutation == "gap":
                data["issues"]["price_gap"] = 1
            with self.subTest(mutation=mutation):
                notes, extra = probe(data, "units", price=True, season=False)
                self.assertEqual(extra, [])
                self.assertIn("价格", notes[0][1])

    def test_monthly_peaks_use_all_products_and_do_not_prove_item_seasonality(self):
        data = analyze(history(), xlsx=True)
        notes, extra = probe(data, "units", price=True, season=True)
        self.assertEqual(extra, [panel(data, "real_price"), panel(data, "units", "month")])
        self.assertEqual(len(notes), 2)
        en, zh = notes[1]
        for fragment in ("2024", "2025", "7 月", "27.00", "单品", "范围"):
            self.assertIn(fragment, zh)
        self.assertIn("month 7", en)
        self.assertIn("individual", en)
        self.assertNotIn("27.00", notes[0][1])
        different, _ = probe(analyze(history((3, 11))), "units", price=False, season=True)
        self.assertIn("峰值月份不一致", different[0][1])
        flats, _ = probe(analyze(history((0, 0))), "units", price=False, season=True)
        self.assertIn("持平", flats[0][1])
        ties, _ = probe(analyze(history((0, 2))), "units", price=False, season=True)
        self.assertIn("并列", ties[0][1])

    def test_no_imputation_or_cherry_picking(self):
        for rows in (history((7,)), history()[2:], history()[:-2], history()[:20]+history()[22:],
                     history()[:-1], history((3, 6, 7))[:24]+history((3, 6, 7))[48:]):
            notes, extra = probe(analyze(rows), "units", price=False, season=True)
            self.assertEqual(extra, [])
            self.assertIn("季节", notes[0][1])
        data = analyze(history())
        for bad in (None, "-1", "NaN", "3.14159"):
            panel(data, "units", "month")["rows"][0][1] = bad
            self.assertFalse(probe(data, "units", price=False, season=True)[1])
        zero = analyze([row[:2]+[0]+row[3:] for row in history()])
        notes, extra = probe(zero, "units", price=True, season=True)
        self.assertFalse(extra)
        self.assertIn("销量为零", notes[0][1])
        self.assertIn("销量", notes[1][1])

    def test_independent_results_no_false_substitution_and_no_partial_scope(self):
        data = analyze(history())
        data["panels"].remove(panel(data, "real_price"))
        notes, extra = probe(data, "units", price=True, season=True)
        self.assertEqual(extra, [panel(data, "units", "month")])
        self.assertIn("成交价", notes[0][1])
        self.assertIn("7 月", notes[1][1])
        for p in data["panels"]:
            if p["metric"] == "units":
                p["metric"] = "observed_units"
        notes, extra = probe(data, "observed_units", price=False, season=True)
        self.assertEqual(extra, [panel(data, "observed_units", "month")])
        self.assertIn("7 月", notes[0][1])
        self.assertEqual(probe(data, "units", price=False, season=False), ([], []))
        for bad in (dict(data, preparation={"excluded": ["incomplete"]}),
                    dict(data, item_dates_aligned=False),
                    dict(data, item_dates_aligned=None)):
            notes, extra = probe(bad, "observed_units", price=True, season=True)
            self.assertEqual(len(notes), 2)
            self.assertFalse(extra)
        self.assertFalse(probe(data, "units", price=False, season=True)[1])
