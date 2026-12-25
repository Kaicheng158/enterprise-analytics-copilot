"""Local decision semantics with synthetic data. No live-provider score."""
from copy import deepcopy
from decimal import Decimal
import json
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import decision, decision_scope, live_studio
from backend.local_tables.live_evidence import catalog
from backend.local_tables.reader import Stop
from tests import test_studio_live as fixture


REFINE = dict(task="refine", by="none", metric="none", order="high",
              drivers=False, decision=False, checks=[])


class StudioDecisionTests(TestCase):
    def setUp(self):
        self.mock = mock = fixture.StudioLiveTests()
        self.addCleanup(mock.doCleanups)
        mock.setUp()
        self.data = mock.result
        self.preparation = dict(sources=self.data["sources"], excluded=[])

    def submit(self, text, parent=None, proposal=REFINE):
        def rescope(filters):
            return decision_scope.recalculate(self.mock.profile.root / "secret.xlsx",
                                              [0, 1], self.preparation, filters)
        self.mock.proposal = proposal
        return self.mock.service.ask(self.data, text, "1"*64, lambda: None,
                                     prior_report=parent, rescope=rescope)

    def leader(self, answer, metric, name, value, rows):
        self.assertEqual(answer["rows"], rows)
        self.assertEqual(answer["focus"]["metric"], metric)
        first = answer["panels"][0]
        self.assertEqual(first["metric"], metric)
        ranked = sorted(first["rows"], key=lambda x: Decimal(x[1]), reverse=answer["focus"]["order"] == "high")
        self.assertEqual((ranked[0][0], Decimal(ranked[0][1])), (name, Decimal(value)))

    def test_goal_change_why_exclusion_and_explicit_reset(self):
        first = self.mock.ask()
        self.leader(first, "units", "C", 720, 144)
        year = self.submit("只看2025年呢？", first)
        self.leader(year, "units", "C", 360, 72)
        changed = self.submit("如果改成利润优先呢？", year, dict(REFINE, metric="profit"))
        self.leader(changed, "profit", "B", 5280, 72)
        why = self.submit("为什么？", changed)
        self.leader(why, "profit", "B", 5280, 72)
        self.assertIn("Comparing ", str(why["insights"]))
        self.assertIn("2025-01", why["focus"]["scope"][0])
        branch = self.submit("Exclude the previous leader", first, dict(REFINE, task="scope"))
        self.leader(branch, "units", "B", 480, 96)
        self.assertNotIn("period", branch["context"]["filters"])
        full = self.submit("Clear all filters", why)
        self.leader(full, "profit", "B", 10560, 144)
        self.assertIsNone(full["focus"]["scope"])
        self.assertEqual(len(self.mock.calls), 6)
        for call, q in zip(self.mock.calls, [fixture.QUESTION, "只看2025年呢？", "如果改成利润优先呢？",
                                            "为什么？", "Exclude the previous leader", "Clear all filters"], strict=True):
            self.assertEqual(len(call["messages"]), 2)
            self.assertEqual(json.loads(call["messages"][1]["content"]), dict(question=q, catalog=catalog(self.data)))

    def test_standalone_calendar_and_direction(self):
        first = self.submit("2025年第二季度，哪款产品销量最低？", proposal=fixture.PLAN)
        self.leader(first, "units", "A", 30, 18)
        self.leader(self.submit("Why?", first), "units", "A", 30, 18)
        self.leader(self.submit("只看2025-11呢？", first), "units", "A", 10, 6)
        self.leader(self.submit("What about the last 3 months?", first), "units", "A", 30, 18)
        self.leader(self.submit("那销量最高呢？", first), "units", "C", 90, 18)

    def test_signed_legacy_comparison_and_missing_context(self):
        prior = self.mock.ask()
        prior.pop("focus")
        prior["context"] = {"topic": "comparison"}
        prior["planning"]["version"] = "studio-live-v1"
        self.leader(self.submit("为什么？", prior), "units", "C", 720, 144)
        for report in (None, dict(prior, topic="other"), dict(prior, planning={}), dict(prior, panels=[])):
            with self.assertRaisesRegex(Stop, "live_context"):
                self.submit("Why?", report)
        self.assertEqual(len(self.mock.calls), 2)

    def test_refuse_unknown_filter_even_when_provider_returns_comparison(self):
        prior = self.mock.ask()
        for q in ("2025年第一季度和第三季度", "2025年Q1至Q2", "November 2025", "2025-01-18", "2025年12月3日",
                  "2025年上半年", "前3个月", "去年", "只看华东", "exclude 2025", "in Europe", "last quarter",
                  "2025-03 to 2025-04", "2025-13", "2025-1x", "2025年且销量大于100", "只看2025年前3个月"):
            with self.subTest(q=q), self.assertRaisesRegex(Stop, "live_filter"):
                self.submit(q, prior, fixture.PLAN)
        self.assertEqual(len(self.mock.calls), 1)

    def test_unknown_or_conflicting_region_is_not_a_partial_filter(self):
        prior = self.mock.ask()
        data = deepcopy(self.data)
        data["panels"].append(dict(by="group", rows=[[x, "1"] for x in ("华东", "华西", "East", "West")]))
        rules, changed, _ = decision_scope.bind(data, "只看华东市场", prior)
        self.assertEqual(rules, {"group": ["include", "华东"]})
        self.assertTrue(changed)
        prior["context"]["filters"] = rules
        for q in ("排除华西", "只看华东新区", "只看华东和未知地区", "only East and Atlantis"):
            with self.subTest(q=q), self.assertRaisesRegex(Stop, "live_filter|live_ambiguous"):
                decision_scope.bind(data, q, prior)
        self.assertEqual(decision_scope.bind(data, "只看华西", prior)[0]["group"], ["include", "华西"])

    def test_reject_ambiguous_and_unavailable_followups(self):
        prior = self.mock.ask()
        with self.assertRaisesRegex(Stop, "live_ambiguous"):
            self.submit("那另一个呢？", prior)
        with self.assertRaisesRegex(Stop, "live_metric"):
            self.submit("如果更看重复购率呢？", prior, fixture.PLAN)
        with self.assertRaisesRegex(Stop, "live_context"):
            self.submit("如果改用利润呢？")
        with self.assertRaisesRegex(Stop, "live_fields"):
            self.submit("What about engagement?", prior, dict(REFINE, task="fields"))
        self.assertEqual(decision.criteria("按利润率比较，不考虑销量"), ["margin_pct"])
        self.assertEqual(decision.criteria("从销量改成利润优先"), ["profit", "units"])

    def test_normalize_open_goals_and_compatible_model_choice(self):
        question = "Which product is the most popular, and why? Also, which should we develop next as our flagship?"
        first = self.submit(question, proposal=dict(fixture.PLAN, metric="sales", drivers=False, decision=False))
        self.leader(first, "units", "C", 720, 144)
        self.assertTrue(first["context"]["decision"])
        self.assertIn("10560.00 for B", str(first["insights"]))
        self.leader(self.submit("What about the bottom line?", first, dict(REFINE, metric="profit")),
                    "profit", "B", 10560, 144)
        overview = self.submit("这份数据告诉我们什么？", proposal=dict(fixture.PLAN, task="overview", metric="sales"))
        self.assertEqual(overview["focus"]["metric"], "sales")
        self.assertGreater(len(overview["panels"]), 1)

    def test_preserve_independent_specialist_and_reject_implicit_rebase(self):
        prior = self.mock.ask()
        local = dict(REFINE, task="local")
        with patch.object(live_studio, "investigate_brief", return_value={}) as tool:
            self.submit("Forecast sales in 2027", proposal=local)
            with self.assertRaisesRegex(Stop, "live_filter"):
                self.submit("Forecast sales in 2027", prior, local)
            self.assertEqual(tool.call_count, 1)

    def test_stale_source_or_incomplete_month_coverage(self):
        bad = dict(self.preparation, sources=deepcopy(self.preparation["sources"]))
        bad["sources"][0]["rows"] += 1
        with self.assertRaisesRegex(Stop, "changed"):
            decision_scope.recalculate(self.mock.profile.root / "secret.xlsx", [0, 1], bad,
                                       {"period": ["2025-01", "2025-12"]})
        with self.assertRaisesRegex(Stop, "live_filter"):
            decision_scope.bind({"panels": [{"by": "month", "rows": [["2025-01"], ["2025-03"]]}]},
                                "last 2 months", None)
