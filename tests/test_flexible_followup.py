"""Seen synthetic follow-ups, frozen before implementation. No real provider.

Baseline aaecd75. Every claim must reconcile against the complete, scoped
records. Every ambiguous or unavailable reference must fail before transport.
Use one recording proposal per fresh question, no retries, no cross-turn payload.
"""
from copy import deepcopy
import json
from unittest import TestCase

from backend.local_tables import decision, decision_scope, engine
from backend.local_tables.live_evidence import catalog
from backend.local_tables.reader import Stop
from tests import test_return_intent as fixtures
from tests.test_ranking_integrity import words

# Candidate Cedar leads quantity (16) and gross (160), Birch leads net (120).
# In the UK only, Birch leads both (9, 90). In Germany, Cedar leads (12, 120).
ROWS = [[fixtures.DAY, name, n, 10, market] for name, n, market in (
    ("Cedar", 4, "United Kingdom"), ("Cedar", -7, "United Kingdom"),
    ("Birch", 9, "United Kingdom"), ("Maple", 6, "United Kingdom"),
    ("Cedar", 12, "Germany"), ("Birch", 3, "Germany"), ("Maple", 2, "Germany"))]
START = "哪个商品的收益最好，建议继续销售什么？"
REFINE = fixtures.REFINE


class FlexibleFollowup(TestCase):
    def setUp(self):
        self.demo = fixtures.ProductReturnTests()
        self.addCleanup(self.demo.doCleanups)
        self.demo.setUp()
        self.ask = self.demo.ask
        self.data = self.load(ROWS)

    def load(self, rows):
        d = self.demo
        d.path = d.tables.input(rows, header=[*fixtures.TRANSACTIONS, "Country"])
        d.data = engine.analyze(d.path, [0], lambda *_: None)
        return d.data

    def test_change_explain_exclude_and_check_same_scope(self):
        questions = [START, "如果改成销量优先，结论会变吗？", "为什么推荐它？风险有哪些？",
                     "排除它以后，结合净交易额和销量，下一款值得复核的商品是什么？"]
        first = self.ask(questions[0])
        self.assertEqual(first["focus"]["metric"], "net")
        second = self.ask(questions[1], REFINE, first)
        self.assertIn("由 Birch 变为 Cedar", words(second, 1))
        self.assertIn("净额", words(second, 1))
        self.assertTrue({"units", "net", "gross", "returns"} <= {p["metric"] for p in second["panels"]})
        saved = deepcopy(second)
        third = self.ask(questions[2], dict(REFINE, metric="gross"), second)
        self.assertEqual(second, saved)
        self.assertEqual(third["focus"]["metric"], "units")
        self.assertEqual(third["rows"], 7)
        self.assertTrue(third["context"]["decision"])
        self.assertIn("冲销", words(third, 1))
        fourth = self.ask(questions[3], dict(REFINE, metric="units"), third)
        self.assertEqual(fourth["context"]["filters"], {"item": ["exclude", "Cedar"]})
        self.assertEqual(fourth["rows"], 4)
        self.assertEqual(fourth["focus"]["metric"], "net")
        self.assertEqual(fourth["panels"][0]["rows"][0][:2], ["Birch", "120.00"])
        self.assertIn("范围", words(fourth, 1))
        for call, q in zip(self.demo.mock.calls, questions, strict=True):
            self.assertEqual(len(call["messages"]), 2)
            self.assertEqual(json.loads(call["messages"][1]["content"]), dict(question=q, catalog=catalog(self.data)))

    def test_aliases_recompute_and_keep_referent(self):
        root = self.ask(START)
        uk = self.ask("那英国呢？", REFINE, root)
        self.assertEqual(uk["context"]["filters"], {"group": ["include", "United Kingdom"]})
        self.assertEqual(uk["rows"], 4)
        self.assertIn("90.00", words(uk, 1))
        self.assertIn("仍为 Birch", words(uk, 1))
        self.assertIn("范围", words(uk, 1))
        german = self.ask("换到德国市场，销量优先呢？", REFINE, uk)
        self.assertEqual(german["context"]["filters"], {"group": ["include", "Germany"]})
        self.assertEqual(german["rows"], 3)
        self.assertEqual(german["panels"][0]["rows"][0][:2], ["Cedar", "12.00"])
        self.assertIn("范围", words(german, 1))
        item = self.ask("它的净交易额是多少？", REFINE, german)
        self.assertEqual((item["rows"], item["panels"][0]["rows"][0][:2]), (1, ["Cedar", "120.00"]))
        self.assertNotIn("仍为", words(item, 1))
        self.assertEqual(self.ask("What about the UK?", REFINE, root)["context"]["filters"], uk["context"]["filters"])

    def test_risk_followup_keeps_reference_and_requires_a_unique_leader(self):
        first = self.ask(START)
        for q in ("风险有哪些？", "What are the risks?", "为什么推荐它？", "Why recommend it?"):
            with self.subTest(q=q):
                r = self.ask(q, dict(REFINE, metric="units"), first)
                self.assertEqual(r["focus"]["metric"], "net")
                self.assertEqual(r["rows"], 7)
                self.assertTrue(r["context"]["decision"])
                self.assertIn("冲销", words(r, 1))
        tied = self.load([ROWS[0], [fixtures.DAY, "Birch", 4, 10, "Germany"]])
        prior = decision.local_report(tied, START)
        for q in ("为什么推荐它？", "排除上一名以后呢？", "Why recommend it?"):
            with self.subTest(q=q), self.assertRaisesRegex(Stop, "live_ambiguous"):
                decision.local_report(tied, q, prior)

    def test_aliases_require_unique_complete_labels_and_unambiguous_scope(self):
        root = self.ask(START)
        for q in ("那法国呢？", "只看英国北部", "只看英国和德国", "那英国和法国呢？", "in the UK and Atlantis",
                  "排除它以后，只看2025年以后", "排除上一名和另一款", "那英国市场和华东市场呢？"):
            with self.subTest(q=q), self.assertRaisesRegex(Stop, "live_filter|live_ambiguous"):
                self.ask(q, REFINE, root)
        self.assertEqual(len(self.demo.mock.calls), 1)
        for extra in (["UK", 10, 10, "Germany"], ["Elm", 1, 4, "UK"]):
            data = self.load([*ROWS, [fixtures.DAY, *extra]])
            with self.assertRaisesRegex(Stop, "live_filter|live_ambiguous"):
                decision_scope.bind(data, "只看 UK", root)

    def test_known_risk_and_unit_cross_checks_override_an_incomplete_plan(self):
        r = self.ask("哪个产品销量最大？综合净交易额和冲销额，为什么？还值得继续销售吗？",
                     dict(fixtures.COMPARE, metric="net"))
        self.assertEqual(r["focus"]["metric"], "units")
        self.assertTrue({"units", "net", "gross", "returns"} <= {p["metric"] for p in r["panels"]})
        changed = self.ask("Prioritize net sales instead of volume. Does the result change?", REFINE, r)
        self.assertEqual(changed["focus"]["metric"], "net")
        self.assertIn("Cedar", words(changed))
        self.assertIn("Birch", words(changed))
        self.assertIn("由 Cedar 变为 Birch", words(changed, 1))
        with self.assertRaisesRegex(Stop, "incomplete_cost"):
            self.ask("那利润最高呢？", REFINE, changed)

    def test_risk_pronouns_still_compare_alternatives(self):
        root = self.ask(START)
        for q in ("它有什么风险？", "它的风险是什么？", "What are its risks?"):
            with self.subTest(q=q):
                report = self.ask(q, REFINE, root)
                self.assertEqual(report["rows"], 7)
                self.assertEqual(report["focus"]["metric"], "net")
                self.assertEqual(report["context"]["filters"], {})
        single = self.ask("它的销量是多少？", REFINE, root)
        self.assertEqual(single["rows"], 2)
        self.assertEqual(single["context"]["filters"], {"item": ["include", "Birch"]})

    def test_short_region_fragments_and_negative_aliases(self):
        root = self.ask(START)
        for q in ("英国呢？", "英国市场呢？", "UK?", "那英国地区呢？"):
            with self.subTest(q=q):
                report = self.ask(q, REFINE, root)
                self.assertEqual(report["rows"], 4)
                self.assertEqual(report["context"]["filters"], {"group": ["include", "United Kingdom"]})
        for q in ("法国呢？", "改成法国市场呢？", "排除它们再看净额", "排除它和其他商品"):
            with self.subTest(q=q), self.assertRaisesRegex(Stop, "live_filter|live_ambiguous"):
                self.ask(q, REFINE, root)
        self.assertEqual(len(self.demo.mock.calls), 5)

    def test_multiple_explicit_goals_do_not_hide_first_goal(self):
        root = self.ask(START)
        chosen = self.ask("净交易额和销量都看，改成销量优先，再看看冲销金额", dict(REFINE, metric="net"), root)
        self.assertEqual(chosen["focus"]["metric"], "units")
        self.assertIn("由 Birch 变为 Cedar", words(chosen, 1))
        self.assertTrue({"net", "units", "gross", "returns"} <= {p["metric"] for p in chosen["panels"]})
        self.assertEqual(self.ask("只看英国，以净交易额为主，同时对照销量", dict(REFINE, metric="units"),
                                  root)["focus"]["metric"], "net")
