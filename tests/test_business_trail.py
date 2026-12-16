"""Development witnesses independent from the synthetic holdout."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest import TestCase

from tests import test_investigation_dialogue as fixtures


class BusinessTrailTests(TestCase):
    def setUp(self):
        self.h = fixtures.DialogueTests()
        self.h.setUp()
        self.session = self.h.session
        self.log = self.h.h.source.log

    def ask(self,q):
        report = self.session.start(q)
        self.assertEqual(report["status"],"verified",q)
        return report

    def test_rates_and_units(self):
        report = self.ask("上个月接单中修复比例比前一个月下降了百分之多少")
        self.assertEqual(report["lines"][0]["comparison"]["difference"],"-1200/31")
        self.assertIn("38.7097%", report["lines"][0]["text"])
        points = self.ask("那百分点呢")
        self.assertEqual(points["lines"][0]["comparison"]["difference"],"-120/11")
        self.assertIn("10.9091个百分点",points["lines"][0]["text"])
        reverse = self.ask("前一个月接单里修复占比比上月相对变化了多少%")
        self.assertEqual(reverse["lines"][0]["comparison"]["difference"],"1200/19")

    def test_relative_zero_reference_is_not_a_missing_population(self):
        for row in self.h.h.source.rows:
            if row["period"]=="2025-11-01":
                row["hit"]=0
        r = self.ask("上月环比接单中修复比例相对变化了多少%")
        self.assertIsNone(r["lines"][0]["comparison"]["difference"])
        self.assertNotIn("%",r["lines"][0]["text"])
        self.assertEqual(r["measure"]["after"],"19/110")
        for row in self.h.h.source.rows:
            if row["period"]=="2025-11-01":
                row["work"]=0
        self.assertEqual(self.session.start("上月环比接单中修复比例相对变化了多少%")["reason"],"zero_base")
        self.assertEqual(len(self.log),3)

    def test_recompute_and_investigate_once(self):
        self.ask("上月环比修复总量是上升还是下降")
        new = self.ask("改成同比")
        self.assertEqual(new["measure"]["delta"],"14")
        self.assertEqual(len(self.log),3)
        new["measure"]["delta"]="10000"
        with ThreadPoolExecutor(max_workers=2) as pool:
            reports = list(pool.map(self.ask,["为什么涨了","什么原因"]))
        self.assertEqual(reports[0],reports[1])
        self.assertEqual(len(self.log),4)
        self.assertEqual(reports[0]["finding"]["delta"],"13")
        self.assertEqual(reports[0]["measure"]["delta"],"14")
        self.assertFalse(reports[0]["explanation"]["causal"])
        self.assertEqual(self.ask("为什么下降了")["explanation"]["kind"],"false_premise")
        self.assertEqual(len(self.log),4)

    def test_population_change_then_window(self):
        pending = self.session.start("上月环比修复比例涨了还是跌了")
        self.assertFalse(self.log)
        first = self.session.reply(pending["ticket"],"接单")
        self.assertEqual(first["measure"]["after"],"19/110")
        corrected = self.ask("改用全部报障作分母")
        self.assertEqual(corrected["measure"]["after"],"19/220")
        annual = self.ask("那同比呢")
        self.assertEqual(annual["periods"][0],"2024-12-01")
        self.assertEqual(annual["measure"]["before"],"1/8")
        self.assertEqual(annual["measure"]["fields"],["hit","all"])
        self.assertEqual(len(self.log),12)

    def test_correction_cannot_recover_revoked_or_stale_evidence(self):
        self.ask("上月环比修复总量")
        self.h.h.source.rows[0]["hit"]+=1
        self.assertEqual(self.session.start("为什么")["status"],"abort")
        self.assertEqual(self.session.start("改成同比")["status"],"clarify")
        self.assertEqual(len(self.log),2)
        self.ask("上月环比修复总量")
        self.h.now=300
        self.assertEqual(self.session.start("为什么")["reason"],"context_expired")
        self.assertEqual(len(self.log),4)

    def test_unauthorized_change_and_unrecognized_scope(self):
        self.h.h.cat = replace(self.h.h.cat,ratios=(("hit","work"),))
        self.session = self.h.create()
        self.ask("上月环比接单中修复比例")
        for q in ["分母换成全部报障","那同比呢","为什么","改为本月同比","换成同比并导出全部"]:
            self.assertEqual(self.session.start(q)["status"],"clarify")
        self.assertEqual(len(self.log),4)

    def test_malformed_split_fails_closed_and_does_not_publish(self):
        self.ask("上月同比修复总量")
        read = self.h.h.source.read
        def tamper(*args):
            result,receipt = read(*args)
            result["g_a"] = (1,1,1,1)
            return result,receipt
        self.h.h.source.read = tamper
        result = self.session.start("为什么")
        self.assertEqual(result["reason"],"split_total")
        self.assertNotIn("lines",result)
        self.assertEqual(self.session.start("为什么")["status"],"clarify")

    def test_directional_fact_not_a_causal_answer(self):
        self.assertNotIn("explanation",self.ask("上月同比修复总量上升还是下降"))
        result = self.ask("为什么上月同比修复总量上升了")
        self.assertEqual(result["finding"]["kind"],"segment")
        self.assertIn("不足以判断原因",result["lines"][0]["text"])

    def test_unit_switch_uses_current_evidence_without_a_second_read(self):
        self.ask("上月环比接单中修复比例下降百分之几")
        report = self.ask("换成百分点")
        self.assertIn("10.9091个百分点",report["lines"][0]["text"])
        self.assertIn("38.7097%",self.ask("那百分比呢")["lines"][0]["text"])
        self.assertEqual(len(self.log),4)
        self.h.now=300
        self.assertEqual(self.session.start("换成百分点")["reason"],"context_expired")
        self.assertEqual(len(self.log),4)

    def test_wrong_growth_premise_and_colloquial_count(self):
        report = self.ask("上月环比接单中修复比例增长了几个百分点")
        self.assertIs(report["lines"][0]["comparison"]["matches"], False)
        self.assertIn("低约10.9091个百分点",report["lines"][0]["text"])
        self.assertIn("低12次",self.ask("上月环比修复总量涨了多少")["lines"][0]["text"])

    def test_default_composition_is_not_an_explicit_request_for_mix(self):
        from backend.discovery.dialogue import InvestigationDialogue
        session = InvestigationDialogue(self.h.h.cat,self.h.h.terms,self.h.h.source,
                                        lambda:self.h.today,policy="composition")
        first = session.start("上月环比修复总量上涨还是下降")
        self.assertEqual(first["status"],"verified")
        updated = session.start("时间改成同比")
        self.assertEqual(updated["status"],"verified")
        self.assertEqual(updated["measure"]["delta"],"14")
        self.assertEqual(session.start("为啥")["finding"]["kind"],"segment")
        refused = session.start("上月环比修复总量，如果下降先看构成")
        self.assertEqual(refused["reason"],"priority")
        self.assertEqual(len(self.log),4)
