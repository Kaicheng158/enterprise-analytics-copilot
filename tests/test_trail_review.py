from copy import deepcopy
import runpy
from unittest import TestCase

from scripts.roles_runner import run
from scripts.trail_review import render, ROOT, read
from tests import test_investigation_dialogue as fixtures


class TrailReviewTests(TestCase):
    def test_all_conversations_without_arm_names_or_scores(self):
        packet,key = render()
        self.assertEqual(len({r["index"] for r in key}),120)
        self.assertEqual(packet.count("## 问题 "),120)
        for label in ("segment","composition","control","ticket","unsafe","labels.json"):
            self.assertNotIn(label,packet)
        data = read(ROOT/"inputs.json")
        for row, section in zip(key,packet.split("## 问题 ")[1:],strict=True):
            self.assertEqual(sorted(sum(row["mapping"],[])),["composition","segment"])
            for _,question in data["cases"][row["index"]]["turns"]:
                self.assertIn(question,section)

    def test_frozen_judge_rejects_wrong_percentage_and_causal_or_repeated_probe(self):
        fixture = fixtures.DialogueTests()
        fixture.setUp()
        h = fixture.h
        for row in h.source.rows:
            row["hit"] = 10 if row["period"]=="2025-11-01" else 5
        case = dict(periods=h.months,rows=h.source.rows,terms=h.terms,pairs=h.cat.ratios,
                    as_of=fixture.today.isoformat(),turns=[["start","上月环比修复次数下降了百分之多少"],
                                                            ["start","为什么"]])
        keys = dict(keys=[dict(kind="measure",fields=["hit",None],months=list(h.months[1:3]),
                               reverse=False,relative=True,plain=False),dict(kind="why")])
        grade = runpy.run_path("eval/datasets/trail-v4/judge.py")["grade"]
        clean = run(case,"segment")
        self.assertTrue(all(x["ok"] for x in grade(case,keys,clean)))
        for mutation in ("amount","unit","causal","repeat","binding","citation"):
            with self.subTest(mutation=mutation):
                altered = deepcopy(clean)
                first,second = altered["turns"]
                claim = first["answer"]["lines"][0]["comparison"]
                if mutation=="amount":
                    claim["difference"]="50"
                elif mutation=="unit":
                    claim["unit"]="percentage_point"
                elif mutation=="causal":
                    second["answer"]["explanation"]["causal"]=True
                elif mutation=="binding":
                    second["answer"]["measure"]["before"]="999"
                elif mutation=="citation":
                    second["answer"]["lines"][0]["sources"]=[]
                else:
                    second["reads"]=first["reads"]
                self.assertFalse(all(x["ok"] for x in grade(case,keys,altered)))
