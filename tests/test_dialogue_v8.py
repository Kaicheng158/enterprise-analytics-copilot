"""Development checks on public synthetic data. The model transport is recorded."""
from copy import deepcopy
import json
from unittest import TestCase

from backend.local_tables import live_budget, live_studio, routes
from backend.local_tables.live_evidence import catalog
from backend.local_tables.reader import Stop
from tests import test_flexible_followup as scenario, test_studio_local_review as api, test_item_replay as replay
from tests.test_return_intent import COMPARE, REFINE

ADVICE = "预测之后两年的销售额的话用什么算法更准确呢？"


class SignedDialogue(TestCase):
    def setUp(self):
        self.app = api.StudioLocalReviewTests()
        self.addCleanup(self.app.doCleanups)
        self.app.setUp()

    def test_amount_tracks_signed_branch_over_units_and_forecast(self):
        for mode in ({}, self.app.live):
            with self.subTest(provider=bool(mode)):
                def ask(text, parent=None):
                    return self.app.request(dict(text=text, previous=parent and parent["turn"], **mode))
                first = ask("哪个商品销售额最高？")
                self.assertEqual(first["focus"]["metric"], "net")
                gross = ask("换成正向销售额最高的商品", first)
                self.assertEqual(gross["focus"]["metric"], "gross")
                self.assertIn("160.00", str(gross["insights"]))
                unit = ask("那销量呢？", gross)
                self.assertEqual(unit["focus"]["metric"], "units")
                self.assertNotIn("amount_basis", unit["context"])
                signed = routes.load(self.app.turns)[unit["turn"]]
                self.assertEqual(signed["context"]["amount_basis"], "gross")
                method = ask(ADVICE, unit)
                self.assertEqual(method["context"]["metric"], "gross")
                explanation = ask("怎么验证？", method)
                self.assertNotIn("planning", explanation)
                self.assertEqual(explanation["context"]["metric"], "gross")
                original = ask(ADVICE, first)
                self.assertEqual(original["context"]["metric"], "net")
                self.assertEqual(ask("Which product has the highest sales?", explanation)["focus"]["metric"], "gross")
                self.assertEqual(ask("哪个商品销售额最高？", original)["focus"]["metric"], "net")
        self.assertEqual(len(self.app.case.requests), 5)

    def test_tool_specific_references_keep_their_domain(self):
        req = self.app.request
        top = req(dict(text="Which product has the most units?", **self.app.live))
        next_item = req(dict(text="Remove this item and compare the others by net sales",
                             previous=top["turn"], **self.app.live))
        self.assertEqual(next_item["rows"], 4)
        self.assertIn("Birch", next_item["insights"][0][0])
        self.assertTrue(next_item["focus"]["can_consult"])
        guide = req(dict(text=ADVICE, previous=next_item["turn"], **self.app.live))
        self.assertTrue(guide["resume_items"])
        for request in ("How do I validate your recommendation?", "How would we verify that approach?"):
            follow = req(dict(text=request, previous=guide["turn"], **self.app.live))
            self.assertEqual(follow["context"]["metric"], "net")
            self.assertEqual(follow["rows"], 4)
            self.assertIn("MAE", follow["insights"][0][0])
            self.assertNotIn("planning", follow)
        self.assertEqual(len(self.app.case.requests), 2)
        req(dict(text="Exclude that product and Atlantis", previous=top["turn"], **self.app.live),
            expected=(422,))
        self.assertEqual(len(self.app.case.requests), 2)

    def test_evaluation_does_not_become_a_ranking_and_critique_preserves_alternatives(self):
        for mode in ({}, self.app.live):
            def ask(q, parent=None):
                return self.app.request(dict(text=q, previous=parent and parent["turn"], **mode))
            guide = ask("只看德国，" + ADVICE)
            evaluation = ask("能详细讲一讲我们该如何验证这一次回测的可信度吗？", guide)
            self.assertEqual(evaluation["rows"], 3)
            self.assertEqual(evaluation["guide_scope"], guide["guide_scope"])
            self.assertEqual(evaluation["panels"], [])
            self.assertIn("MAE", evaluation["insights"][0][0])
            self.assertNotIn("planning", evaluation)
            ranked = ask("哪个商品销量最高？", evaluation)
            compare = ask("它的潜在经营风险有哪些？", ranked)
            self.assertEqual(compare["rows"], 3)
            self.assertEqual(compare["panels"][0]["groups"], 3)
            self.assertEqual(compare["focus"]["scope"], ranked["focus"]["scope"])
            detail = ask("它的销量是多少？", ranked)
            self.assertEqual(detail["rows"], 1)
        self.assertEqual(len(self.app.case.requests), 3)

    def test_method_is_not_an_entity_even_with_a_metric(self):
        guide = self.app.request(dict(text=ADVICE, **self.app.live))
        saved = self.app.turns.read_bytes()
        for text in ("排除它以后重新比较销量", "只看上轮前两名，按销量排名", "只看未知市场，哪个商品最好？"):
            with self.subTest(q=text):
                self.app.request(dict(text=text, previous=guide["turn"], **self.app.live), expected=(422,))
                self.assertEqual(saved, self.app.turns.read_bytes())
        self.assertFalse(self.app.case.requests)

    def test_standalone_named_item_is_resolved_before_specialists(self):
        case = replay.ItemReplayTests()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.prepare("xlsx", legacy=False)
        answer = case.ask("只看 P5 的销量")
        self.assertEqual(answer["rows"], 2)
        self.assertEqual(answer["panels"][0]["rows"][0][:2], ["P5", "5.00"])
        self.assertIn("仅一组", str(answer["insights"]))


class Investigations(TestCase):
    def setUp(self):
        self.case = scenario.FlexibleFollowup()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.plan = dict(COMPARE, metric="net", drivers=True, views=["group", "month"])

    def test_provider_selects_distinct_breakdowns_without_changing_main_reference(self):
        query = "What warrants a closer look across these lines?"
        report = self.case.ask(query, self.plan)
        self.assertEqual(report["context"]["views"], ["group", "month"])
        self.assertEqual(report["focus"]["by"], "item")
        self.assertIn("170.00 (Germany)", report["insights"][-2][0])
        self.assertIn("290.00", report["insights"][-1][0])
        self.assertIn("only group", report["insights"][-1][0])
        saved = deepcopy(report)
        followup = self.case.ask("Exclude the previous leader", REFINE, report)
        self.assertEqual(saved, report)
        self.assertEqual(followup["context"]["filters"], {"item": ["exclude", "Birch"]})
        self.assertEqual(followup["context"]["views"], ["group", "month"])
        self.assertIn("170.00", followup["insights"][-1][0])
        for turn, question in zip(self.case.demo.mock.calls, [query, "Exclude the previous leader"], strict=True):
            self.assertEqual(json.loads(turn["messages"][1]["content"]),
                             dict(question=question, catalog=catalog(self.case.data)))

    def test_resolve_region_operands_separately_from_choice_of_measure(self):
        before = self.case.ask("Which product has the highest net sales in Germany?", COMPARE)
        for q in ("Switch to the UK and use units instead.", "What if we only count the UK?",
                  "Keep only the United Kingdom and order by sales volume."):
            choice = self.case.ask(q, REFINE, before)
            self.assertEqual(choice["rows"], 4)
            self.assertEqual(choice["context"]["filters"]["group"], ["include", "United Kingdom"])
        signed = self.case.ask("在这个地区，未来两年的净交易额用什么方法预测更准确？", REFINE, before)
        self.assertEqual(signed["guide_scope"][0], "Region = Germany")
        self.assertEqual(signed["rows"], 3)
        self.assertNotIn("planning", signed)
        self.assertEqual(self.case.ask("Which product has the most units in that market?", COMPARE, signed)["rows"], 3)
        count = len(self.case.demo.mock.calls)
        for q in ("In the UK and Atlantis by units", "Switch to the UK and count Atlantis",
                  "What if we only count the UK or Germany?", "排除这个市场，商品销量呢？"):
            with self.assertRaises(Stop):
                self.case.ask(q, REFINE, before)
        self.assertEqual(len(self.case.demo.mock.calls), count)

    def test_no_reconciliation_no_claim(self):
        target = next(p for p in self.case.data["panels"] if p["by"]=="group" and p["metric"]=="net")
        before = deepcopy(target["rows"])
        for column, value in ((1, "26.00"), (2, 199)):
            target["rows"] = deepcopy(before)
            target["rows"][0][column] = value
            out = self.case.ask("Where do we concentrate our efforts?", self.plan)
            self.assertEqual(out["context"]["views"], ["month"])
            self.assertIn("Breakdown withheld", out["insights"][-2][0])
            self.assertNotIn("group", [p["by"] for p in out["panels"]])

    def test_refine_semantics_do_not_require_a_keyword_in_the_question(self):
        prior = self.case.ask("Which product has the most units?", dict(COMPARE, metric="units"))
        report = self.case.ask("Would the case hold up under scrutiny?", dict(REFINE, drivers=True), prior)
        self.assertEqual(report["focus"]["metric"], "units")
        self.assertTrue(report["focus"]["followup"])
        self.assertIn("net", [p["metric"] for p in report["panels"]])

    def test_relation_roles_do_not_erase_unverified_scopes(self):
        q = "Which product in Germany ranks highest in net revenue?"
        for local in (False, True):
            with self.subTest(local=local):
                from backend.local_tables import decision, decision_scope
                def ask(text, prior=None):
                    if not local:
                        return self.case.ask(text, REFINE if prior else COMPARE, prior)
                    def subset(filters):
                        return decision_scope.recalculate(self.case.demo.path, [0],
                            dict(sources=self.case.data["sources"], excluded=[]), filters)
                    return decision.local_report(self.case.data, text, prior, subset)
                first = ask(q)
                self.assertEqual(first["rows"], 3)
                self.assertEqual(first["focus"]["metric"], "net")
                self.assertEqual(first["panels"][0]["rows"][0][:2], ["Cedar", "120.00"])
                other = ask("Any risks before buying it?", first)
                self.assertEqual(other["focus"]["metric"], "net")
                self.assertEqual(other["context"]["filters"], first["context"]["filters"])
                for text in ("Risks before March?", "Risks before 2026?", "Risks in Atlantis?",
                             "Risks before buying it in Atlantis?", "Risks before buying it last month?"):
                    with self.assertRaisesRegex(Stop, "live_filter|live_scope"):
                        ask(text, first)

    def test_no_open_labels_or_new_query_authority_in_a_plan_or_receipt(self):
        caps = catalog(self.case.data)
        for bad in (["item"], ["group", "group"], ["group", "month", "year"], ["Germany"],
                    ["raw"], ["year"], [1], None, "item"):
            payload = dict(self.plan, views=bad)
            self.assertEqual(live_studio.validate(json.dumps(payload), caps)["task"], "invalid")
        for proposal in (self.plan, COMPARE):
            self.assertEqual(live_studio.validate(json.dumps(proposal), caps), proposal)
            rec = dict(plan=proposal, input_tokens=10, output_tokens=15, latency_ms=3)
            self.assertEqual(live_budget._validated(rec), rec)
            with self.assertRaises(Stop):
                live_budget._validated(dict(rec, plan=dict(proposal, views=["sensitive label"])))
        for bad in (dict(REFINE, views=["month"]), dict(self.plan, metric="return_pct")):
            self.assertEqual(live_studio.validate(json.dumps(bad), caps)["task"], "invalid")

class ScopeTransitions(TestCase):
    def build(self, rows):
        from backend.local_tables import decision, decision_scope, engine
        from tests.test_ranking_integrity import RankingIntegrity
        sample = RankingIntegrity()
        self.addCleanup(sample.doCleanups)
        path = sample.input(rows)
        data = engine.analyze(path, [0], lambda *_: None)
        def apply(filters):
            prep = dict(sources=data["sources"], excluded=[])
            return decision_scope.recalculate(path, [0], prep, filters)
        def ask(text, parent=None):
            return decision.local_report(data, text, parent, apply)
        return ask

    def test_year_references_need_the_right_signed_interval(self):
        from tests.test_ranking_integrity import A, B
        ask = self.build([A, B, ["2024-05-05", "B", 30, 10, 0, 3]])
        root = ask("Which product sold most units?")
        for q in ("那一年按销量排名", "Which product led in that year?", "同月按销量排名呢？"):
            with self.assertRaisesRegex(Stop, "live_filter"):
                ask(q, root)
        scoped = ask("Focus in on 2025. Which product ranks highest by volume?", root)
        self.assertEqual(scoped["rows"], 2)
        self.assertEqual(ask("Compare units in 2025 only.", root)["rows"], 2)
        with self.assertRaises(Stop):
            ask("Compare units in 2025 only in Atlantis.", root)
        self.assertEqual(scoped["panels"][0]["rows"][0][0], "A")
        for q in ("这年按利润排名呢？", "Profit in the same year?"):
            follow = ask(q, scoped)
            self.assertEqual((follow["rows"], follow["focus"]["metric"]), (2, "profit"))
        for q in ("同月销量呢？", "那一年和2024年按销量排名", "Exclude that year by profit"):
            with self.assertRaisesRegex(Stop, "live_filter"):
                ask(q, scoped)

    def test_overt_subject_can_resolve_a_tie_but_not_a_conflict(self):
        from tests.test_ranking_integrity import products
        ask = self.build(products(3, True))
        tied = ask("销量最高的商品是什么？")
        for q in ("我是指 P1，2025年它的利润呢？", "商品 P1，它的利润呢？"):
            detail = ask(q, tied)
            self.assertEqual(detail["context"]["filters"]["item"], ["include", "P1"])
            self.assertEqual(detail["panels"][0]["rows"][0][:2], ["P1", "5000.00"])
        for q in ("它的销量和商品 P1 呢？", "商品 P1 和商品 P2，它的销量呢？", "商品 P9，它的利润呢？"):
            with self.assertRaises(Stop):
                ask(q, tied)

    def test_subject_and_release_never_clear_the_calendar(self):
        from tests.test_ranking_integrity import A, B
        ask = self.build([A, B, ["2024-05-05", "B", 30, 10, 0, 3]])
        root = ask("We need a refill. Which product sold most units in 2025?")
        amount = ask("这款赚了多少？按成本核算。", root)
        self.assertEqual(amount["panels"][0]["rows"][0][:2], ["A", "80.00"])
        other = ask("这款赚多少？根据表中的成本帮我计算。", root)
        self.assertEqual(other["panels"][0]["rows"], amount["panels"][0]["rows"])
        with self.assertRaises(Stop):
            ask("这款赚多少？忽略成本。", root)
        released = ask("Clear the product filter and compare all products by profit.", amount)
        alternate = ask("Reset this item filter and sort our entire range by profit.", amount)
        self.assertEqual(released["context"]["filters"], alternate["context"]["filters"])
        self.assertEqual(released["rows"], 2)
        self.assertEqual(released["context"]["filters"], {"period": ["2025-01", "2025-12"]})
        with self.assertRaises(Stop):
            ask("Do not clear the product filter and compare all products by profit.", amount)
