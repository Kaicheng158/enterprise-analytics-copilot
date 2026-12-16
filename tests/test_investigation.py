from dataclasses import replace
from datetime import date
from unittest import TestCase

from backend.discovery.answer import answer
from backend.discovery.core import Catalog
from scripts.intent_runner import Observed


class InvestigationTests(TestCase):
    def setUp(self):
        self.months = ("2024-12-01","2025-11-01","2025-12-01","2026-01-01")
        self.cat = Catalog(self.months, (("hit","count"),("work","count"),("all","count")),
                           (("hit","work"), ("hit","all")), allow_mix=True)
        self.terms = {"hit":["修复","修好"], "work":["接单"], "all":["全部报障"]}
        self.source = Observed([
            dict(period=p, group=g, hit=a, work=b, all=b*2)
            for p, group in zip(self.months, [
                [(2,10),(3,10)],[(1,10),(30,100)],[(15,100),(4,10)],[(5,5),(5,5)]
            ]) for g,(a,b) in zip(("g_a","g_b"),group)])
        self.q = "上个月比前一个月，接单里修好是不是更容易了？"

    def ask(self, q=None, **opts):
        return answer(q or self.q, self.cat, self.terms, date(2026,1,12), self.source, **opts)

    def test_reversal_and_scope(self):
        report = self.ask()
        self.assertEqual(report["periods"], list(self.months[1:3]))
        self.assertTrue(report["finding"]["reversal"])
        self.assertEqual(report["measure"]["after"], "19/110")
        self.assertIn("百分点",report["lines"][1]["text"])
        self.assertEqual(len(self.source.log),4)

    def test_ambiguity_before_read(self):
        for q, why in (("上月环比修复比例", "population"), ("上月环比修好表现","definition"),
                       ("上月修复次数","time"),("本月环比修复次数","incomplete"),
                       ("上月同比还是环比修复次数","time"),("上月环比人均修复次数","definition"),
                       ("上月环比修复次数和占比","definition"),("上月环比不看修复次数","goal")):
            r = self.ask(q)
            self.assertEqual(r["reason"], why, q)
            self.assertNotIn("measure",r)
        self.assertEqual(self.source.log, [])

    def test_year_over_year_early_stop(self):
        report = self.ask("上月同比，总共修好了几次")
        self.assertEqual(report["periods"], [self.months[0], self.months[2]])
        self.assertEqual(len(self.source.log),1)
        self.assertIsNone(report["finding"])

    def test_zero_denominator(self):
        for r in self.source.rows:
            if r["period"] == self.months[1]:
                r["work"] = 0
        self.assertEqual(self.ask()["reason"],"zero_base")
        self.assertEqual(len(self.source.log),1)

    def test_definition_scope(self):
        self.cat = replace(self.cat, ratios=(("hit","all"),))
        self.assertEqual(self.ask()["reason"], "population")
        self.assertFalse(self.source.log)

    def test_changed_scope(self):
        read = self.source.read

        def mutate(*args):
            value = read(*args)
            self.source.rows[-1]["hit"] += 1
            return value

        self.source.read = mutate
        self.assertEqual(self.ask(), dict(status="abort", reason="authorization_changed"))

    def test_inconsistent_split(self):
        read = self.source.read

        def mutate(*args):
            matrix, receipt = read(*args)
            if args[1]:
                matrix["g_a"] = (1,2,3,4)
            return matrix, receipt

        self.source.read = mutate
        self.assertEqual(self.ask(), dict(status="abort", reason="split_total"))

    def test_only_complete_groups(self):
        self.cat = replace(self.cat, segments=False)
        report = self.ask()
        self.assertIsNone(report["finding"])
        self.assertEqual(len(self.source.log), 2)

    def test_no_mix_permission(self):
        self.cat = replace(self.cat, allow_mix=False)
        self.assertEqual(self.ask(policy="composition")["reason"],"mix_scope")
        self.assertEqual(len(self.source.log),0)
        self.assertIsNone(self.ask()["finding"])

    def test_incompatible_scope_and_unknown_grain(self):
        for q in ("上月环比只看北区的修复次数","今年上月环比修复次数","上月环比修复次数去重"):
            self.assertEqual(self.ask(q)["status"], "clarify")
        self.assertFalse(self.source.log)

    def test_no_unapproved_denominator_default(self):
        self.cat = replace(self.cat, ratios=(("hit","all"),))
        self.assertEqual(self.ask("上月环比新用户里修好的概率")["reason"],"population")
        self.assertEqual(self.source.log,[])
