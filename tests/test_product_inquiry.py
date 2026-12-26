"""Seen, synthetic development checks. No provider, delivery or held-out cases."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import brief, decision, decision_scope
from backend.local_tables.reader import Stop
from scripts.verify_product_inquiry import QUESTIONS, verify_turn
from tests import test_ranking_integrity as pricing
from tests.test_studio_live import fixture, PLAN


class ProductInquiryTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "products.xlsx"
        self.data = fixture(self.path)
        self.tables = pricing.RankingIntegrity()
        self.addCleanup(self.tables.doCleanups)

    def ask(self, text, parent=None):
        def replay(filters):
            prep = dict(sources=self.data["sources"], excluded=[])
            return decision_scope.recalculate(self.path, [0, 1], prep, filters)
        return brief.investigate_brief(self.data, text, parent and parent["context"],
                                       prior_report=parent, rescope=replay)

    def test_five_turn_recalculation_and_revision_branch(self):
        reports = []
        for i, q in enumerate(QUESTIONS):
            prior = reports[-1] if reports else None
            saved = deepcopy(prior)
            r = self.ask(q, prior)
            self.assertEqual(prior, saved)
            self.assertNotIn("planning", r)
            verify_turn(r, i)
            reports.append(r)
        branch = self.ask("Exclude the previous leader", reports[0])
        self.assertIn("B (480.00)", branch["insights"][0][0])
        self.assertNotIn("period", branch["context"]["filters"])
        self.assertNotIn("inquiry", reports[2])

    def test_same_goal_calculation_with_opposing_proposal(self):
        for text in ("哪款产品销量最高同时利润最低？",
                     "Which product has the highest sales volume and lowest profit?"):
            for r in (self.ask(text), decision.reconcile(self.data, text, dict(PLAN, order="low"),
                                                       None, {}, False, text)):
                self.assertEqual(r["focus"]["order"], "high")
                self.assertIn("Meets all criteria · C", r["insights"][0][0])
                self.assertIn("C（720.00）", pricing.words(r, 1))
                self.assertIn("C（4320.00）", pricing.words(r, 1))
                self.assertNotIn("试点", pricing.words(r, 1))
                self.assertIn("Meets all criteria", pricing.slide(r))

    def test_disjoint_and_tied_extremes(self):
        r = self.ask("哪款产品销量最高且利润最高？")
        self.assertIn("No product meets all criteria", r["insights"][0][0])
        data = self.tables.build(pricing.products(41, tied=True))
        joint = decision.local_report(data, "哪款商品利润最低同时销量最高？")
        self.assertIn("Meets all criteria · P0.", joint["insights"][0][0])
        self.assertEqual(joint["focus"]["order"], "low")
        with self.assertRaisesRegex(Stop, "live_ambiguous"):
            self.ask("哪个产品销量最高或最低？")

    def test_loss_search_uses_entire_ranking_and_checks_premise(self):
        self.assertIn("未发现", self.ask("哪些商品销量高却亏损，为什么？")["insights"][0][1])
        rows = pricing.products(100)
        rows[0][-1], rows[-1][-1] = 5, 12
        for ext in ("csv", "xlsx"):
            data = self.tables.build(rows, ext=ext)
            report = decision.local_report(data, "哪些商品有亏损？")
            self.assertIn("1 of 100", report["insights"][0][0])
            self.assertIn("P99", report["insights"][0][0])
            self.assertIn("-1802.00", pricing.words(report))
            leader = decision.local_report(data, "销量最高的商品亏损吗？")
            self.assertIn("none of 1", leader["insights"][0][0])
            self.assertNotIn("P99", pricing.words(leader))

    def test_action_uses_demand_profit_tradeoff_in_both_languages(self):
        for q in ("哪个商品最受欢迎？应该主推哪款产品？",
                  "Which product is the most popular, and why? Also, which product should I focus on "
                  "developing next as our future flagship?", "我应该主推哪款产品？"):
            a = self.ask(q)
            self.assertIn("C (720.00)", pricing.words(a))
            self.assertIn("10560.00 for B", pricing.words(a))
            changed = self.ask("What if we prioritize profit?", a)
            self.assertEqual(changed["focus"]["metric"], "profit")
            self.assertEqual(self.ask("What if we prioritize units sold?", changed)["focus"]["metric"], "units")

    def test_unsupported_filters_and_misleading_targets_do_not_change_scope(self):
        r = self.ask("哪种产品最受欢迎？")
        for q in ("只看2024年和2025年", "只看未知区域", "which product is best in Canada?", "还有呢？",
                  "哪个产品留存率最高？", "如果只考虑销量超过500的商品呢？", "Which product has the highest net sales?"):
            with self.subTest(q=q), self.assertRaises(Stop):
                self.ask(q, r)
        with self.assertRaisesRegex(Stop, "live_context"):
            decision.prior_plan(r)
        with self.assertRaisesRegex(Stop, "live_context"):
            decision.prior_plan(dict(r, planning=dict(provider="deepseek")), local=True)
        self.assertIsNone(decision.local_report(self.data, "Forecast monthly sales by product next quarter"))

    def test_refunds_and_unaligned_costs_cannot_authorize_a_pilot(self):
        r = self.tables.build([pricing.A + [150], pricing.B + [0]], header=pricing.HEADER + ["RefundAmount"])
        for q in ("哪个商品净销售额最高？", "退货扣减后的利润最高的商品是什么？"):
            with self.assertRaisesRegex(Stop, "refund_basis"):
                decision.local_report(r, q)
        result = decision.local_report(r, "哪些商品销量高却亏损？")
        self.assertIn("Loss check withheld", pricing.words(result))
        self.assertNotIn("试点", pricing.words(result, 1))
        self.assertIn("A (10.00)", pricing.words(result))

    def test_scope_change_recomputes_direction_and_price_question(self):
        first = self.ask("Which product sold the most units? Are cheaper products selling more? Is it seasonal?")
        self.assertEqual(len(first["inquiry"]), 2)
        second = self.ask("只看2025年", first)
        self.assertIn("两个完整自然年", pricing.words(second, 1))
        self.assertIn("3 对", pricing.words(second, 1))
        self.assertNotIn("持平", pricing.words(second, 1))
        self.assertEqual(self.ask("为什么？", self.ask("哪款商品销量最低？"))["focus"]["order"], "low")


    def test_preserve_referent_and_require_unique_answer(self):
        first = self.ask("销量最高的产品是哪个？")
        for q in ("它的利润是多少？", "What is its profit?"):
            a = self.ask(q, first)
            self.assertIn("C recorded 4320.00", pricing.words(a))
            self.assertEqual(a["rows"], 48)
            self.assertNotIn("10560", pricing.words(a))
        self.assertIn("A recorded 240.00", pricing.words(self.ask("商品A的销量是多少？")))
        joint = self.ask("哪款产品销量最高和利润最高？")
        for q in ("它的利润是多少？", "排除上次第一名"):
            with self.assertRaisesRegex(Stop, "live_ambiguous"):
                self.ask(q, joint)

    def test_price_extreme_is_not_a_price_relationship(self):
        for q, product, value in (("哪款产品价格最高？", "A", "45"), ("Which product is cheapest?", "C", "27"),
                                  ("推荐最便宜的产品", "C", "27")):
            answer = self.ask(q)
            self.assertEqual(answer["focus"]["metric"], "real_price")
            self.assertIn(product + " (" + value, pricing.words(answer))
            self.assertNotIn("inquiry", answer)
        for q in ("哪款产品客单价最高？", "哪款产品成本最高？", "Which product has the highest brand recognition?"):
            with self.assertRaisesRegex(Stop, "live_metric"):
                self.ask(q)

    def test_negated_objective_is_not_a_joint_goal(self):
        for q in ("不要按销量排名，哪款产品最赚钱？", "推荐利润最高的商品，而不是销量最高的商品",
                  "Which product has the highest profit, not the most units?"):
            a = self.ask(q)
            self.assertEqual(a["focus"]["metric"], "profit")
            self.assertIn("B (10560.00)", pricing.words(a))
            self.assertNotIn("No product meets", pricing.words(a))
