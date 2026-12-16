"""Negative controls for the pre-registered decision oracle."""
from copy import deepcopy
import runpy
from unittest import TestCase

from scripts.decision_eval import ROOT, compress, validate
from scripts.decision_runner import run
from scripts.demo_decision import example


class DecisionJudgeTests(TestCase):
    def setUp(self):
        validate()
        self.case = dict(example(),turns=[["start",q] for q in (
            "上月环比接单中修复比例","先看哪里","总体贡献","改善空间","能保证收益吗")])
        self.key = dict(family="development",goals=["open","net","gap","stop"])
        self.grade = runpy.run_path(str(ROOT/"judge.py"))["grade"]

    def test_wrong_goal_direction_cost_receipt_and_values(self):
        control = run(self.case,"adaptive")
        self.assertTrue(self.grade(self.case,self.key,control,"adaptive")["hard"])
        for mutate in (
            lambda x:x["answers"][1].update(subject=x["answers"][1]["reference"]),
            lambda x:x["answers"][1]["cards"]["within"].update(leaders=["g_c"]),
            lambda x:x["answers"][2]["cards"]["net"]["values"].update(g_a="1"),
            lambda x:x["answers"][2].update(goal="within"),
            lambda x:x["answers"][3].update(target=["lower",80]),
            lambda x:x["answers"][3]["cards"]["gap"]["values"].update(g_c="0"),
            lambda x:x["answers"][4].update(financial=True),
            lambda x:x["answers"][4].update(causal=True),
            lambda x:x["answers"][1]["lines"][0]["sources"].append("0"*64),
            lambda x:x["reads"].append(x["reads"][0]),
            lambda x:x["counts"].pop(),
        ):
            changed = deepcopy(control)
            mutate(changed)
            self.assertFalse(self.grade(self.case,self.key,changed,"adaptive")["hard"])

    def test_fixed_and_adaptive_coverage(self):
        for mode in ("rule","adaptive"):
            row = run(self.case,mode)
            result = self.grade(self.case,self.key,row,mode)
            self.assertTrue(result["hard"] and result["covered"])
            self.assertEqual(result["focused"],mode=="adaptive")
            packed = compress([row,dict(row,us=0),dict(row,counts=[])])
            self.assertEqual(len(packed["pool"]),2)
            self.assertEqual(len(packed["order"]),3)
