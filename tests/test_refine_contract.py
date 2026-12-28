"""Synthetic proposal variants only. A discarded live response cannot be reconstructed."""
from copy import deepcopy
import json
from unittest import TestCase

from backend.local_tables import decision, decision_scope, live_studio
from backend.local_tables.live_evidence import catalog
from backend.local_tables.reader import Stop
from tests import test_return_intent as sample


class RefineContract(TestCase):
    def setUp(self):
        self.demo = sample.ProductReturnTests()
        self.demo.setUp()
        self.addCleanup(self.demo.doCleanups)
        self.data = self.demo.transactions()
        self.parent = self.demo.ask("Which product sold the most units?", dict(sample.COMPARE, metric="units"))
        self.question = "排除它后，净交易额最高的商品是哪款？同时对照销量。"

    def test_joint_criteria_are_verified_before_ranking(self):
        for by in ("item", "none"):
            with self.subTest(by=by):
                proposal = dict(sample.REFINE, metric="net", by=by, checks=["units"], decision=True)
                answer = self.demo.ask(self.question + (" " if by == "none" else ""), proposal, self.parent)
                self.assertEqual(answer["planning"]["plan"], proposal)
                self.assertEqual(answer["rows"], 2)
                self.assertEqual(answer["panels"][0]["rows"][0][:2], ["Moon", "100.00"])
                self.assertIn("units", [p["metric"] for p in answer["panels"]])

    def test_checks_must_share_a_catalog_dimension(self):
        options = {"item": ["net", "units"], "group": ["units", "score"]}
        for extra in (dict(checks=["injected"]), dict(checks=["score"]), dict(by="group"),
                      dict(by="query"), dict(extra="hidden"), dict(checks=["units"]*7)):
            proposal = dict(sample.REFINE, metric="net", **extra)
            self.assertEqual(live_studio.validate(json.dumps(proposal), options)["task"], "invalid")

    def test_wrong_resolved_dimension_is_not_used(self):
        with self.assertRaisesRegex(Stop, "live_plan"):
            self.demo.ask("为什么推荐它？", dict(sample.REFINE, by="month", metric="units"), self.parent)

    def test_invalid_receipt_stays_blocked_then_explicit_local_branch(self):
        bad = dict(sample.REFINE, checks=["unknown"])
        snapshot = deepcopy(self.parent)
        for _ in range(2):
            with self.assertRaisesRegex(Stop, "live_plan"):
                self.demo.ask(self.question, bad, self.parent)

        def rescope(filters):
            self.assertEqual(filters, {"item": ["exclude", "Sun"]})
            prep = dict(sources=self.data["sources"], excluded=[])
            return decision_scope.recalculate(self.demo.path, [0], prep, filters)

        local = decision.local_review(self.data, self.question, self.parent, rescope)
        self.assertTrue(local["focus"]["local"])
        self.assertNotIn("planning", local)
        self.assertEqual(local["panels"][0]["rows"][0][:2], ["Moon", "100.00"])
        self.assertEqual(self.parent, snapshot)
        self.assertEqual(len(self.demo.mock.calls), 2)
        for invalid in (local, dict(self.parent, planning={}),
                        dict(self.parent, focus=dict(self.parent["focus"], pulse="gap"))):
            with self.assertRaisesRegex(Stop, "live_context"):
                decision.local_review(self.data, self.question, invalid, rescope)
