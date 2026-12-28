"""Synthetic comparisons, no model calls. Check the full population before slicing."""
from copy import deepcopy
from unittest import TestCase

from backend.local_tables import decision, product_inquiry
from tests import test_ranking_integrity as fixtures


class TransactionChoices(TestCase):
    def setUp(self):
        self.source = fixtures.RankingIntegrity()
        self.addCleanup(self.source.doCleanups)
        self.rows = [["Stable", 30, 6], ["Stable", -1, 6], ["Bulk", 100, 4],
                     ["Bulk", -90, 4], ["Second", 50, 3], ["Second", -1, 3]]

    def data(self, rows):
        return self.source.build([["2026-02-02", *r] for r in rows],
                                 header=["Date", "Product", "Quantity", "UnitPrice"])

    def ask(self, rows, metric="net"):
        data = self.data(rows)
        text = "Which product has the highest net sales? What should we keep selling?" if metric == "net" else "哪个产品销量最高，应该重点卖什么？"
        return decision.reconcile(data, text, dict(fixtures.PLAN, metric=metric, checks=["net","gross","returns","units"]),
                                  None, {}, False, text)

    def test_amount_lead_and_volume_countercheck_beyond_first_page(self):
        r = self.ask(self.rows + [[f"SKU{i}", 60, 2] for i in range(250)])
        self.assertEqual(len(r["panels"][0]["rows"]), 10)
        en = fixtures.words(r)
        self.assertIn("Transaction check · Stable", en)
        self.assertIn("180.00 − 6.00 = 174.00", en)
        self.assertIn("Decision check · Bulk", en)
        self.assertIn("90.00%", en)
        self.assertIn("未核实利润", fixtures.words(r, 1))
        self.assertNotIn("试点", fixtures.words(r, 1))

    def test_high_volume_does_not_hide_reversals_or_thin_evidence(self):
        r = self.ask(self.rows, "units")
        zh = fixtures.words(r, 1)
        self.assertIn("交易核对 · Bulk", zh)
        self.assertIn("400.00 − 360.00 = 40.00", zh)
        self.assertIn("90.00%", zh)
        self.assertIn("决策对照 · Stable", zh)
        self.assertIn("仅 2 行", zh)
        self.assertIn("冲销", zh)
        self.assertNotIn("试点", zh)

    def test_null_denominator_and_no_positive_net_do_not_create_advice(self):
        r = self.ask([["A", -7, 2], ["B", -9, 1]])
        zh = fixtures.words(r, 1)
        self.assertIn("没有正净交易额", zh)
        self.assertNotIn("复核候选", zh)
        self.assertNotIn("冲销占比 0.00%", zh)

    def test_different_samples_or_bad_reconciliation_stop_comparison(self):
        r = self.ask(self.rows)
        for i, replacement in ((1, "6.01"), (2, 999)):
            broken = deepcopy(r)
            p = next(p for p in broken["panels"] if p["metric"] == "returns")
            next(row for row in p["rows"] if row[0] == "Stable")[i] = replacement
            broken["insights"] = []
            product_inquiry.investigate(broken, self.data(self.rows), {},
                                        price=False, season=False, loss=False, proactive=True)
            zh = fixtures.words(broken, 1)
            self.assertIn("无法对齐", zh)
            self.assertNotIn("交易核对 · Stable", zh)
            self.assertNotIn("复核候选", zh)

    def test_tie_does_not_select_an_arbitrary_product(self):
        r = self.ask(self.rows + [["Also", 29, 6]])
        self.assertIn("并列", fixtures.words(r, 1))
        self.assertNotIn("交易核对 · Stable", fixtures.words(r, 1))
        self.assertNotIn("复核候选", fixtures.words(r, 1))

    def test_followup_checks_reliance_and_recomputes_the_remaining_rank(self):
        data = self.data(self.rows)
        first = decision.local_report(data, "哪个商品销量最高？")
        risk = decision.local_report(data, "它有什么风险？", first)
        words = fixtures.words(risk, 1)
        self.assertIn("1 行正向交易和 1 行冲销", words)
        self.assertIn("若暂不计入 Bulk", words)
        self.assertIn("Second", words)
        self.assertIn("50.00", words)
        self.assertNotIn("若暂不计入", fixtures.words(first, 1))
        self.assertEqual(risk["context"]["filters"], {})
        self.assertEqual(risk["rows"], len(self.rows))

    def test_multiple_extremes_answered_separately_on_unmatched_dates(self):
        r = decision.local_report(self.data(self.rows), "销量最高和净交易额最高的商品分别是谁？")
        zh = fixtures.words(r, 1)
        self.assertIn("多项排名暂不能合并判断", zh)
        self.assertIn("销量最高为 Bulk", zh)
        self.assertIn("净额最高为 Stable", zh)
        self.assertNotIn("试点", zh)

    def test_price_and_season_gaps_still_provide_reproducible_observations(self):
        data = self.source.build([["2026-02-02", *r] for r in self.rows] +
                                 [["2026-03-03", "Second", 6, 3]],
                                 header=["Date", "Product", "Quantity", "UnitPrice"])
        text = "什么产品相对来说最受欢迎？是不是越便宜的产品越卖得好？和季节时间有关系吗？"
        r = decision.local_report(data, text)
        zh = fixtures.words(r, 1)
        self.assertIn("正向销售额除以正销量", zh)
        self.assertIn("Bulk（4.00", zh)
        self.assertIn("Second（3.00", zh)
        self.assertIn("2026-02", zh)
        self.assertIn("有记录的 2 个月", zh)
        self.assertIn("不能证明季节性", zh)
        self.assertNotIn("每年销量峰值", zh)
        self.assertNotIn("所有价格不同", zh)
