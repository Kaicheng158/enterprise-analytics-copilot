from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction
from unittest import TestCase

from tests import test_investigation_dialogue as fixtures


class ContributionTests(TestCase):
    def setUp(self):
        self.f = fixtures.DialogueTests()
        self.f.setUp()

    def test_direction_and_exact_additivity(self):
        s=self.f.session
        s.start("前一个月修复总量比上月高吗")
        first=s.start("哪个组贡献最大")["contribution"]
        self.assertEqual(first["values"],{"g_a":"-14","g_b":"26"})
        self.assertEqual(first["leaders"],["g_b"])
        s.start("反过来呢")
        self.assertEqual(s.start("各组贡献多少")["contribution"]["total"],"-12")
        self.assertEqual(len(self.f.h.source.log),2)

    def test_share_uses_overall_population_even_for_simpson_reversal(self):
        s=self.f.session
        s.start("上月环比接单中修复比例")
        r=s.start("各组贡献多少")
        parts=r["contribution"]
        self.assertEqual(parts["values"],{"g_a":"140/11","g_b":"-260/11"})
        self.assertEqual(parts["total"],"-120/11")
        self.assertEqual(len(r["lines"][0]["sources"]),3)
        self.assertEqual(len(self.f.h.source.log),4)
        self.assertFalse(parts["causal"])

    def test_new_splits_once_across_threads_and_why(self):
        s=self.f.session
        s.start("上月同比修复总量")
        with ThreadPoolExecutor(max_workers=2) as pool:
            a,b=pool.map(s.start,["分组贡献多少","按分组拆解贡献"])
        self.assertEqual(a,b)
        self.assertEqual(a["contribution"]["total"],"14")
        self.assertEqual(s.start("为什么高")["finding"]["delta"],"13")
        self.assertEqual(len(self.f.h.source.log),2)

    def test_all_leaders_and_no_direction_on_zero(self):
        for delta in [0,2]:
            for row in self.f.h.source.rows:
                row["hit"]=5+(delta if row["period"]=="2025-12-01" else 0)
            self.f.session.start("上月环比修复次数")
            parts=self.f.session.start("各组贡献多少")["contribution"]
            self.assertEqual(parts["leaders"],[] if not delta else ["g_a","g_b"])
            self.assertEqual(sum(map(Fraction,parts["values"].values())),2*delta)

    def test_authorization_change_disallows_cached_partition(self):
        s=self.f.session
        s.start("上月环比修复总量")
        self.f.h.source.rows[0]["work"]+=1
        self.assertEqual(s.start("分组贡献多少")["status"],"abort")
        self.assertEqual(len(self.f.h.source.log),2)

    def test_no_mix_no_new_reads(self):
        self.f.h.cat=replace(self.f.h.cat,allow_mix=False)
        s=self.f.create()
        s.start("上月同比接单中修复比例")
        n=len(self.f.h.source.log)
        self.assertEqual(s.start("哪个组贡献最大")["status"],"clarify")
        self.assertEqual(len(self.f.h.source.log),n)
