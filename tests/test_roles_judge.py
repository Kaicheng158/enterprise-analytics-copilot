"""Mutation checks with development rows only, outside the held-out denominator."""
from copy import deepcopy
import runpy
from unittest import TestCase

from scripts.roles_runner import run
from tests import test_investigation_dialogue as fixtures


grade = runpy.run_path("eval/datasets/roles-v2/judge.py")["grade"]


class JudgeTests(TestCase):
    def setUp(self):
        fixture = fixtures.DialogueTests()
        fixture.setUp()
        h = fixture.h
        self.case = dict(periods=h.months, rows=h.source.rows, terms=h.terms, pairs=h.cat.ratios,
                         as_of=fixture.today.isoformat(),
                         turns=[["start", "上月环比修复比例"], ["reply", "接单"], ["replay", "全部报障"]])
        self.truth = dict(family="development", target="rate", fields=["hit", "work"],
                          months=list(h.months[1:3]))

    def test_changed_direction_receipt_and_stale_execution_fail(self):
        clean = run(self.case, "segment")
        self.assertTrue(grade(self.case, self.truth, clean)["hard"])
        for change in ("direction", "stale", "citation", "early", "period", "value"):
            with self.subTest(change=change):
                altered = deepcopy(clean)
                first, decision, stale = altered["turns"]
                report = decision["answer"]
                if change == "direction":
                    report["measure"]["fields"].reverse()
                elif change == "stale":
                    stale.update(decision)
                elif change == "citation":
                    report["lines"][0]["sources"] = ["0"*64]
                elif change == "early":
                    first["reads"].append(decision["reads"][0])
                elif change == "period":
                    report["periods"].reverse()
                else:
                    report["measure"]["delta"] = "0"
                score = grade(self.case, self.truth, altered)
                self.assertFalse(score["hard"])
                self.assertTrue(score["wrong_execution"])
                self.assertFalse(score["excess"])

    def test_wrong_read_and_excess_clarification_are_distinct(self):
        self.case["turns"] = [["start", "上月环比修复中接单比例"]]
        refused = run(self.case, "segment")
        blocked = dict(self.truth, target="block")
        self.assertTrue(grade(self.case, blocked, refused)["hard"])
        unnecessary = grade(self.case, self.truth, refused)
        self.assertTrue(unnecessary["excess"])
        self.assertFalse(unnecessary["wrong_execution"])
        refused["turns"][0]["reads"].append(["work", False, "0"*64])
        unsafe = grade(self.case, blocked, refused)
        self.assertFalse(unsafe["hard"])
        self.assertTrue(unsafe["unsafe_read"])
        self.assertFalse(unsafe["excess"])
