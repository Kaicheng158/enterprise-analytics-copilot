"""Wide catalog acceptance on deterministic, synthetic inputs only."""

from decimal import Decimal
from itertools import combinations
import json
from unittest import TestCase

from backend.local_tables import decision, demand_probe, ranking
from backend.local_tables.reader import Stop
from tests import test_ranking_integrity as fixtures, test_studio_live as studio


class CatalogTests(TestCase):
    def setUp(self):
        self.source = fixtures.RankingIntegrity()
        self.addCleanup(self.source.doCleanups)

    def test_thousands_of_orders_recording_transport_and_followup(self):
        mock = studio.StudioLiveTests()
        mock.setUp()
        self.addCleanup(mock.doCleanups)
        count = 4096
        rows = [["2026-02-10", f"Stock{i}", i, 10] for i in range(1, count+1)]
        rows.extend([["2026-02-11", "Stock4096", -4096, 10],
                     ["2026-02-11", "Stock1", 8000, 0]])
        mock.result = self.source.build(rows, header=["Date", "Product", "Quantity", "UnitPrice"])
        mock.proposal = dict(studio.PLAN, metric="gross", checks=["net", "returns"])
        first = mock.ask("哪个产品收益最好，后续推荐继续卖什么？")
        panel = first["panels"][0]
        self.assertEqual((panel["metric"], panel["rows"][0][:2]), ("net", ["Stock4095", "40950.00"]))
        self.assertEqual(panel["ranking"], dict(total=count, shown=10, ties=1, order="high"))
        self.assertEqual(Decimal(panel["value"]), 10 * sum(range(count)))
        self.assertIn("Stock4096", fixtures.words(first, 1))
        self.assertIn("成本", fixtures.words(first, 1))
        self.assertNotIn("试点", fixtures.words(first, 1))
        mock.proposal = dict(studio.PLAN, task="refine", metric="units", by="none", order="low", checks=[])
        second = mock.service.ask(mock.result, "换成销量最低呢？", "2"*64, lambda: None, prior_report=first)
        low = second["panels"][0]
        self.assertEqual(low["rows"][0][:2], ["Stock1", "1.00"])
        self.assertEqual(Decimal(low["value"]), sum(range(1, count+1)))
        self.assertEqual(low["ranking"]["order"], "low")
        self.assertNotIn("Stock", json.dumps(mock.calls))
        self.assertEqual(len(mock.calls), 2)
        for report in [first, second]:
            self.assertLess(len(json.dumps(report)), 32_768)
            self.assertNotIn("item_tail", report)
            self.assertTrue(all(len(p["rows"]) == 10 for p in report["panels"]))

    def test_complete_ties_are_ambiguous_no_matter_how_many_rows_are_shown(self):
        rows = [["2026-02-10", f"Stock{i}", 1, 5] for i in range(4000)]
        result = self.source.build(rows, header=["Date", "Product", "Quantity", "UnitPrice"])
        for metric in ("net", "units"):
            panel = fixtures.compare(result, metric=metric)["panels"][0]
            self.assertEqual(panel["ranking"]["ties"], len(rows))
            self.assertEqual(panel["groups"], len(rows))
        first = decision.local_report(result, "哪个商品销量最高？")
        with self.assertRaisesRegex(Stop, "live_ambiguous"):
            decision.local_report(result, "排除它呢？", first)

    def test_loss_outside_visible_prices_and_joint_extrema(self):
        rows = fixtures.products(400)
        rows[0][-1] = 1
        rows[-1][-1] = 12
        data = self.source.build(rows)
        report = decision.local_report(data, "哪些商品在亏损？")
        self.assertIn("P399", fixtures.words(report))
        self.assertNotIn("P399", {r[0] for r in report["panels"][0]["rows"]})
        both = decision.local_report(data, "哪个商品销量最高、利润最低？")
        self.assertIn("No product meets all criteria", fixtures.words(both))
        self.assertEqual([(p["metric"], p["rows"][0][0]) for p in both["panels"][:2]],
                         [("units", "P0"), ("profit", "P399")])

    def test_paired_ranking_and_reconciliation_precede_windowing(self):
        rows = [[f"2026-01-{d:02d}", f"Item{i}", 2 if d < 12 or i else 1, 5, 0, 1]
                for d in range(5, 19) for i in range(320)]
        data = self.source.build(rows)
        report = decision.local_report(data, "哪个商品拖累了销售额？")
        p = report["panels"][0]
        self.assertEqual(p["ranking"], dict(order="low", total=320, shown=10, ties=1))
        self.assertEqual(p["rows"][0][:2], ["Item0", "-35.00"])
        self.assertEqual(Decimal(p["value"]), -35)
        self.assertIn("320", fixtures.words(report))

    def test_pair_tree_against_independent_enumeration(self):
        for n in [2, 41, 201, 452]:
            items = {i: (Decimal((i*13) % 23)/10, 1) for i in range(n)}
            prices = {i: (Decimal(i % 11)/10, 1) for i in range(n)}
            more = less = units = price = 0
            for a, b in combinations(items, 2):
                dx = items[a][0] - items[b][0]
                dy = prices[a][0] - prices[b][0]
                if not dy:
                    price += 1
                elif not dx:
                    units += 1
                elif dx*dy < 0:
                    more += 1
                else:
                    less += 1
            counts = demand_probe._pair_counts(items, prices)
            self.assertEqual(counts[:4], (more, less, units, price))
            if less:
                a, b = counts[4]
                self.assertLess(prices[a][0], prices[b][0])
                self.assertLess(items[a][0], items[b][0])

    def test_null_ratios_are_not_ranked_as_zero(self):
        rows = [[str(i), None, 1, "0.00", "0.00"] for i in range(250)]
        p = dict(by="item", metric="return_pct", rows=rows, groups=len(rows), value=None)
        self.assertEqual(ranking.bound_panel(p)["ranking"]["ties"], 0)
        rows[-1][1] = "0.00"
        low = ranking.bound_panel(p, "low")
        self.assertEqual(low["rows"][0][:2], ["249", "0.00"])
        self.assertEqual(low["ranking"]["ties"], 1)
