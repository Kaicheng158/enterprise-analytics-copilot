"""Check the frozen grader with separate development data, without private keys."""
from copy import deepcopy
import runpy
from unittest import TestCase

from scripts.roles_runner import run
from tests import test_investigation_dialogue as fixtures


grade = runpy.run_path("eval/datasets/time-v3/judge.py")["grade"]


class TimeJudgeTests(TestCase):
    def setUp(self):
        fixture = fixtures.DialogueTests()
        fixture.setUp()
        h = fixture.h
        self.case = dict(periods=h.months, rows=h.source.rows, terms=h.terms, pairs=h.cat.ratios,
                         as_of=fixture.today.isoformat(),
                         turns=[["start", "前一个月修复总量比上个月高吗"]])
        self.truth = dict(kind="development", fields=["hit", None], months=list(h.months[1:3]),
                          op="gt", reverse=True)
        self.result = run(self.case, "segment")
        self.assertTrue(grade(self.case, self.truth, self.result)["passed"])

    def test_wrong_order_claim_text_unit_and_evidence(self):
        for change in ("period", "operator", "decision", "sign", "unit", "timeline",
                       "month", "verdict", "amount", "direction", "receipt", "omission"):
            with self.subTest(change=change):
                altered = deepcopy(self.result)
                lines = altered["turns"][0]["answer"]["lines"]
                direct = lines[0]
                claim = direct["comparison"]
                if change == "period":
                    claim["subject"] = claim["reference"]
                elif change == "operator":
                    claim["operator"] = "lt"
                elif change == "decision":
                    claim["matches"] = False
                elif change == "sign":
                    claim["difference"] = "-12"
                elif change == "unit":
                    claim["unit"] = "percentage_point"
                elif change == "timeline":
                    del lines[1]
                elif change == "receipt":
                    direct["sources"] = ["f"*64]
                elif change == "omission":
                    del lines[0]
                else:
                    before, after = {"month": ("2025-11", "2025-12"), "verdict": ("是的", "不是"),
                                     "amount": ("12次", "13次"), "direction": ("高", "低")}[change]
                    direct["text"] = direct["text"].replace(before, after)
                self.assertFalse(grade(self.case, self.truth, altered)["passed"])

    def test_omission_is_not_a_wrong_execution_or_clarification(self):
        del self.result["turns"][0]["answer"]["lines"][0]
        row = grade(self.case, self.truth, self.result)
        self.assertTrue(row["facts"])
        self.assertFalse(row["directed"] or row["misexecution"] or row["excess"])
        self.assertEqual(row["error"], "omission")
