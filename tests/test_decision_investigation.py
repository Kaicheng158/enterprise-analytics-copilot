"""Seen synthetic development gates for contextual investigation. No provider.

Baseline 2546e24. Test both deterministic local and recording responses.
An unresolved subject, contradictory scope, absent metric or incomplete
reconciliation must never produce an attributed recommendation.
"""
from copy import deepcopy
import json
from unittest import TestCase

from backend.local_tables import decision, decision_scope
from backend.local_tables.live_evidence import catalog
from backend.local_tables.reader import Stop
from tests import test_flexible_followup as fixture
from tests.test_ranking_integrity import words
from tests.test_return_intent import COMPARE, DAY, REFINE


class DecisionInvestigation(TestCase):
    def setUp(self):
        self.sample = fixture.FlexibleFollowup()
        self.addCleanup(self.sample.doCleanups)
        self.sample.setUp()
        self.ask = self.sample.ask
        self.calls = self.sample.demo.mock.calls
        self.data = self.sample.data

    def test_undo_only_the_last_exclusion_and_keep_the_market(self):
        questions = ["只看英国，哪个产品净交易额最高？", "排除它，改为销量优先。",
                     "再排除这一轮的第一名，剩下谁？", "撤销上一次排除，回到净交易额优先。", "恢复全部商品"]
        first = self.ask(questions[0], dict(COMPARE, metric="net"))
        second = self.ask(questions[1], REFINE, first)
        snapshot = deepcopy(second)
        third = self.ask(questions[2], REFINE, second)
        self.assertEqual(third["rows"], 2)
        self.assertEqual(third["context"]["filters"], {"group": ["include", "United Kingdom"],
                                                       "item": ["exclude", "Birch", "Maple"]})
        self.assertIn("Birch", third["focus"]["scope"][1])
        self.assertIn("Maple", third["focus"]["scope"][1])
        self.assertEqual(third["panels"][0]["rows"][0][:2], ["Cedar", "4.00"])
        fourth = self.ask(questions[3], REFINE, third)
        self.assertEqual(fourth["rows"], 3)
        self.assertEqual(fourth["focus"]["metric"], "net")
        self.assertEqual(fourth["context"]["filters"], second["context"]["filters"])
        restored = self.ask(questions[4], REFINE, fourth)
        self.assertEqual(restored["rows"], 4)
        self.assertEqual(restored["context"]["filters"], first["context"]["filters"])
        self.assertEqual(second, snapshot)
        for q, call in zip(questions, self.calls, strict=True):
            self.assertEqual(json.loads(call["messages"][1]["content"]),
                             dict(question=q, catalog=catalog(self.data)))

    def test_branch_to_previous_runner_up_and_top_two(self):
        first = self.ask(fixture.START)  # net: Birch 120, Cedar 90, Maple 80
        for q in ("上轮第二名的销量呢？", "How many units did the previous runner-up sell?"):
            with self.subTest(q=q):
                report = self.ask(q, REFINE, first)
                self.assertEqual(report["rows"], 3)
                self.assertEqual(report["context"]["filters"]["item"], ["include", "Cedar"])
                self.assertEqual(report["panels"][0]["rows"][0][:2], ["Cedar", "16.00"])
        pair = self.ask("只看上轮前两名，改按销量比较，两者差距多大？", REFINE, first)
        self.assertEqual(pair["rows"], 5)
        self.assertEqual(pair["context"]["filters"]["item"], ["include", "Birch", "Cedar"])
        self.assertIn("Cedar", pair["insights"][0][1])
        self.assertIn("4.00", pair["insights"][0][1])
        self.assertEqual(self.ask("它的净额多少？", REFINE, pair)["rows"], 3)

    def test_tied_or_unresolved_references_block_before_call(self):
        self.sample.load([*fixture.ROWS, [DAY, "Ash", 9, 10, "Germany"]])
        prior = self.ask(fixture.START)
        for q in ("上轮第二名的销量呢？", "只看上轮前两名，按净额比较", "对比上轮前两名和第三名",
                  "撤销上次排除", "只看上轮前两名同时排除它", "改看另一个指标"):
            with self.subTest(q=q), self.assertRaisesRegex(Stop, "live_ambiguous|live_filter"):
                self.ask(q, REFINE, prior)
        self.assertEqual(len(self.calls), 1)

    def test_investigate_outside_display_window_and_explain_tradeoff(self):
        # A non-leader has 900/970 of reversals. Net without it is 290 + 250.
        rows = fixture.ROWS + [[DAY, "Outlier", -90, 10, "Germany"]]
        rows += [[DAY, f"Tail-{i}", 1, 1, "Germany"] for i in range(250)]
        data = self.sample.load(rows)
        for r in (decision.local_report(data, "这份数据里有什么值得关注的风险？下一步怎么做？"),
                  self.ask("What stands out in this dataset? Where should we focus and why?",
                           dict(COMPARE, task="overview", metric="net", drivers=True))):
            self.assertEqual(r["focus"]["metric"], "net")
            self.assertEqual(len(r["panels"][0]["rows"]), 10)
            self.assertIn("Outlier", words(r))
            self.assertIn("92.78%", words(r))
            self.assertIn("540.00", words(r))
            self.assertIn("-360.00", words(r))
            self.assertIn("Cedar", words(r))
            self.assertIn("Birch", words(r))
            self.assertIn("30.00", words(r))
            self.assertNotIn("试点", words(r, 1))
            self.assertFalse(r["context"]["filters"])

    def test_check_all_products_even_when_leaders_reconcile(self):
        from backend.local_tables.transaction_checks import inspect
        report = self.ask(fixture.START)
        reversal = next(p for p in report["panels"] if p["metric"] == "returns")
        next(row for row in reversal["rows"] if row[0] == "Maple")[1] = "0.01"
        notes, valid = inspect(report, stress=True)
        self.assertFalse(valid)
        self.assertIn("无法对齐", notes[0][1])

    def test_requested_metrics_need_explicit_results_even_if_proposal_omits_them(self):
        query = "以销量为主，也对照净交易额和冲销金额。哪个产品适合继续卖，为什么？"
        result = self.ask(query, dict(COMPARE, metric="gross"))
        self.assertEqual(result["focus"]["metric"], "units")
        self.assertIn("净交易额少 30.00", words(result, 1))
        self.assertIn("销量多 4.00", words(result, 1))
        self.assertIn("冲销额", words(result, 1))
        followup = self.ask("如果反过来以净额为主呢？", REFINE, result)
        self.assertEqual(followup["focus"]["metric"], "net")
        self.assertIn("由 Cedar 变为 Birch", words(followup, 1))
        self.assertIn("净交易额少 30.00", words(followup, 1))

    def test_scope_replay_rejects_invalid_operators_and_values(self):
        prep = dict(sources=self.data["sources"], excluded=[])
        for spec in (["drop", "Ash"], ["exclude"], ["exclude", ""], ["include", "Cedar", "Cedar"]):
            with self.subTest(spec=spec), self.assertRaisesRegex(Stop, "selection"):
                decision_scope.recalculate(self.sample.demo.path, [0], prep, {"item": spec})

    def test_negated_changes_never_apply_a_positive_filter_or_spend(self):
        root = self.ask(fixture.START)
        excluded = self.ask("排除它", REFINE, root)
        snapshot = deepcopy(excluded)
        for q in ("不排除上轮第一名", "不要排除它", "先别去掉它", "不要撤销上次排除", "先不恢复全部商品",
                  "不要只看上轮前两名", "不要只看英国", "不要恢复全部数据", "别改成只看英国",
                  "Don't exclude it", "Do not undo the last exclusion", "Never restore all products",
                  "Do not clear all filters", "Don't compare the previous top two by units"):
            with self.subTest(q=q), self.assertRaisesRegex(Stop, "live_ambiguous|live_filter"):
                self.ask(q, REFINE, excluded)
        self.assertEqual(excluded, snapshot)
        self.assertEqual(len(self.calls), 2)

    def test_independent_metrics_each_get_their_own_leader(self):
        for q in ("销量和净额分别最高的商品是哪款？", "销量和净交易额各自最高的产品分别是谁？",
                  "Which products lead in units and net sales respectively?"):
            with self.subTest(q=q):
                for r in (decision.local_report(self.data, q), self.ask(q, COMPARE)):
                    self.assertIn("销量最高为 Cedar（16.00）", words(r, 1))
                    self.assertIn("净额最高为 Birch（120.00）", words(r, 1))
                    self.assertNotIn("同时满足", words(r, 1))
                    self.assertFalse(r["context"]["decision"])
        three = self.ask("哪个商品销量最高？哪个净额最高？哪款冲销额最低？")
        self.assertIn("冲销额最低为 Birch, Maple（0.00）", words(three, 1))
        self.assertIn("净额最高为 Birch", words(three, 1))
        self.assertFalse(three["focus"].get("can_pair"))
        with self.assertRaisesRegex(Stop, "live_ambiguous"):
            self.ask("排除它", REFINE, three)
        uk = self.ask("只看英国", REFINE, three)
        self.assertIn("销量最高为 Birch（9.00）", words(uk, 1))
        self.assertIn("净额最高为 Birch（90.00）", words(uk, 1))
        self.assertNotIn("同时满足", words(uk, 1))

    def test_a_missing_secondary_metric_does_not_hide_a_supported_result(self):
        r = self.ask("哪个产品销量和利润分别最高？")
        self.assertIn("销量最高为 Cedar（16.00）", words(r, 1))
        self.assertIn("推算利润证据不足", words(r, 1))
        self.assertNotIn("试点", words(r, 1))
        self.assertNotIn("profit", [p["metric"] for p in r["panels"]])
        with self.assertRaisesRegex(Stop, "incomplete_cost"):
            self.ask("如果优先考虑利润呢？", REFINE, r)
