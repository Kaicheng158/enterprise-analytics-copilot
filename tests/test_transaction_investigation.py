"""Synthetic checks of signed transaction investigation, in cents and source-row numbers."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import operating_import as op
from scripts.verify_table_brief import workbook
from tests.test_import_adversity import digest, select

TX = ["InvoiceDate", "StockCode", "Quantity", "UnitPrice", "Private"]
FIRST, SECOND = "2026-01-05", "2026-01-12"


class TransactionInvestigation(TestCase):
    def read(self, records, ext="csv", rolling=False, **changes):
        with TemporaryDirectory(prefix="eac-investigation-") as tmp:
            path = Path(tmp, "ledger." + ext)
            rows = [TX] + [[*r, "do-not-export"] for r in records]
            if ext == "xlsx":
                workbook(path, [rows])
            else:
                with path.open("w", encoding="utf-8", newline="") as out:
                    csv.writer(out).writerows(rows)
            choices = dict(select(path), period="recent", basis="net")
            choices.update(changes)
            state = dict(key="ab"*32, watch=[], prior="") if rolling else None
            result = op.read(path, digest(path), choices, rolling=state)
            self.assertNotIn("do-not-export", json.dumps(result))
            return result

    def stats(self, *args, **kwargs):
        return self.read(*args, **kwargs)["report"]["summary"]["products"]

    def test_hidden_reversal_and_driver_below_display_cutoff_with_late_evidence(self):
        # 143 times across 14 days split evenly by week. First 20 displayed
        # SKUs cannot account for either reversal. Excluded rows must not win.
        records = [[f"2026-01-{5+n%14:02}", f"S{n//14%23}", 1, 1] for n in range(2002)]
        records.extend([[FIRST, "Ω", 1, 100], [FIRST, "Ω", -1, 25], [FIRST, "Ω", -1, 50],
                        [SECOND, "Ω", 1, 100], [SECOND, "Ω", -2, 50], [SECOND, "B", 1, -130],
                        ["2026-01-19", "outside", -1, 2000]])
        for ext in ("csv", "xlsx"):
            with self.subTest(ext=ext):
                doc = self.read(records, ext, rolling=True)
                report = doc["report"]
                self.assertEqual(len(report["products"]), 40)
                self.assertTrue(all(p["sku"].startswith("S") for p in report["products"]))
                stats = report["summary"]["products"]
                self.assertEqual(stats["excluded"], 1)
                info = stats["investigation"]
                self.assertEqual(info["reasons"], ["products"])
                self.assertEqual((info["net"], info["delta"], info["growth"]), ([102600, 87100], -15500, "-15.11"))
                self.assertEqual((info["reversals"], info["reversalCount"], info["focusTies"]), (30500, 2, 1))
                self.assertEqual(info["adjusted"], dict(net=[100100, 87100], delta=-13000,
                                                         growth="-12.99", days=[7, 7]))
                self.assertEqual(info["focus"]["sku"], "Ω")
                self.assertEqual(info["focus"]["refunds"], [7500, 10000])
                self.assertEqual(info["focus"]["refundRows"], [2006, 2008])
                self.assertEqual(info["focus"]["net"], [2500, 0])
                self.assertEqual(info["focus"]["present"], [True, True])
                self.assertEqual([(d["sku"], d["delta"]) for d in info["drivers"]], [("B", -13000), ("Ω", -2500)])
                self.assertEqual(info["drivers"][0]["present"], [False, True])
                evidence = {r[0]: r[1:] for r in doc["evidence"]["products"]["rows"]}
                for item in [info["focus"], *info["drivers"]]:
                    for n in item["rows"]:
                        self.assertEqual(evidence[n], list(map(str, records[n-2])))
                self.assertNotIn("outside", json.dumps(doc))
                self.assertNotIn("investigation", doc["rolling"])
                self.assertEqual(info, self.stats(records, ext)["investigation"])

    def test_incomplete_days_ties_and_absent_sku_not_verified_zero(self):
        rows = [[FIRST, "B", -2, 10], [FIRST, "A", -1, 20], [FIRST, "C", 10, 10],
                [SECOND, "D", 1, 20], [SECOND, "C", 3, 10], [SECOND, "E", 1, 20]]
        for order in (rows, rows[::-1]):
            result = self.stats(order)["investigation"]
            self.assertEqual(result["focusTies"], 2)
            self.assertEqual(result["focus"]["sku"], "A")
            self.assertEqual(result["focus"]["present"], [True, False])
            self.assertEqual(result["adjusted"]["net"], [8000, 7000])
            self.assertEqual(result["adjusted"]["growth"], "-12.50")
            self.assertEqual(result["reasons"], ["coverage", "products"])
            self.assertEqual([x["sku"] for x in result["drivers"]], ["C", "A", "B"])

    def test_nonpositive_bases_and_empty_scope_do_not_create_rates(self):
        for amount in (10, 11):
            rows = [[FIRST, "A", -1, amount], [FIRST, "B", 1, 10], [SECOND, "B", 1, 8]]
            result = self.stats(rows)["investigation"]
            self.assertIsNone(result["growth"])
            self.assertEqual(result["adjusted"]["growth"], "-20.00")
            result = self.stats([*rows, [FIRST, "C", -1, 30], [FIRST, "C", 1, 40]])["investigation"]
            self.assertIsNone(result["adjusted"]["growth"])
            self.assertIsNotNone(result["growth"])
        result = self.stats([[FIRST, "A", 1, 3], [SECOND, "A", -1, 1]])["investigation"]
        self.assertIsNone(result["adjusted"])
        self.assertEqual(result["growth"], "-133.33")
        rows = [[SECOND, "Z", 1, 5]]
        self.assertNotIn("investigation", self.stats(rows))
        self.assertNotIn("investigation", self.stats(rows, period="single"))
        self.assertNotIn("investigation", self.stats([[FIRST, "A", 1, 1], [SECOND, "B", 1, ""]]))

    def test_growth_is_rounded_once_and_positive_transactions_do_not_trigger_reversals(self):
        rows = [[f"2026-01-{d:02}", "A", 1, 1] for d in range(5, 19)]
        rows.extend([[FIRST, "B", 1, 73], [SECOND, "B", 1, "73.10"]])
        info = self.stats(rows)["investigation"]
        self.assertEqual(info["reasons"], [])
        self.assertEqual((info["growth"], info["delta"]), ("0.13", 10))
        self.assertEqual((info["focus"], info["adjusted"], info["reversalCount"]), (None, None, 0))
        self.assertEqual([d["sku"] for d in info["drivers"]], ["B"])
        rows[-1][-1] = "72.90"
        self.assertEqual(self.stats(rows)["investigation"]["growth"], "-0.13")
        rows[-1][-1] = "73.00"
        self.assertEqual(self.stats(rows)["investigation"]["drivers"], [])

    def test_removal_can_reduce_day_coverage_or_reverse_the_observed_trend(self):
        rows = [[f"2026-01-{d:02}", "A", 1, 1] for d in range(5, 19)]
        rows.extend([[FIRST, "B", 1, 50], [SECOND, "B", 1, 40],
                     [FIRST, "A", 1, -20], [SECOND, "A", 1, -1]])
        result = self.stats(rows)["investigation"]
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["growth"], "24.32")
        self.assertEqual(result["adjusted"]["days"], [1, 1])
        self.assertEqual(result["adjusted"]["growth"], "-20.00")
        self.assertEqual(result["drivers"][0]["delta"], 1900)
