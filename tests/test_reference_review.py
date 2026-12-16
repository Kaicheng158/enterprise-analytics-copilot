"""Mutation witnesses use separate development fixtures, not the sealed labels."""
from copy import deepcopy
import runpy
from unittest import TestCase

from scripts.reference_review import render,ROOT,STAGES
from scripts.roles_runner import run
from tests import test_investigation_dialogue as fixtures


class ReferenceReviewTests(TestCase):
    def test_all_cases_blinded_and_unscored(self):
        for part,size in STAGES.items():
            packet,key=render(part)
            self.assertEqual(len({r["index"] for r in key}),size)
            self.assertEqual(packet.count("## 问题 "),size)
            for name in ("segment","old","composition","false_premise","ticket","private.json"):
                self.assertNotIn(name,packet)
            for row in key:
                self.assertEqual(sorted(sum(row["mapping"],[])),["old","segment"])

    def test_denial_orientation_display_and_contribution_mutations(self):
        f=fixtures.DialogueTests()
        f.setUp()
        h=f.h
        case=dict(terms=h.terms,pairs=h.cat.ratios,rows=h.source.rows,periods=h.months,
                  as_of=f.today.isoformat(),turns=[["start",q] for q in
                  ("前一个月修复次数比上月高吗","为什么高","各组贡献多少")])
        keys=[dict(action=op,earlier=True,fields=["hit",None],months=list(h.months[1:3]),
                   relative=False) for op in ("read","why","parts")]
        grade=runpy.run_path(str(ROOT/"judge.py"))["grade"]
        clean=run(case,"segment")
        self.assertTrue(all(r["error"] is None for r in grade(case,dict(keys=keys),clean)))
        for field in ("denial","causal","reference","extra_read","amount","leaders","citation"):
            with self.subTest(field=field):
                altered=deepcopy(clean)
                first,why,parts=altered["turns"]
                if field=="denial":
                    why["answer"]["explanation"]["kind"]="false_premise"
                elif field=="causal":
                    why["answer"]["explanation"]["causal"]=True
                elif field=="reference":
                    first["answer"]["lines"][0]["comparison"]["reference"]="unknown"
                elif field=="extra_read":
                    why["reads"]=first["reads"]
                elif field=="amount":
                    parts["answer"]["contribution"]["total"]="0"
                elif field=="leaders":
                    parts["answer"]["contribution"]["leaders"]=[]
                else:
                    parts["answer"]["lines"][0]["sources"]=[]
                self.assertTrue(any(r["error"] for r in grade(case,dict(keys=keys),altered)))
