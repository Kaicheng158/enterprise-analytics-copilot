from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest import TestCase

from backend.discovery.dialogue import InvestigationDialogue
from tests import test_investigation as base


class DialogueTests(TestCase):
    def setUp(self):
        self.h = base.InvestigationTests("runTest")
        self.h.setUp()
        self.today = date(2026,1,13)
        self.now = 0
        self.session = self.create()

    def create(self):
        return InvestigationDialogue(self.h.cat,self.h.terms,self.h.source,
                                     lambda:self.today,clock=lambda:self.now)

    def test_three_choices_before_first_read(self):
        first = self.session.start("最近修好表现如何")
        self.assertEqual(first["reason"], "definition")
        second = self.session.reply(first["ticket"], "占比")
        self.assertEqual(second["reason"], "population")
        self.assertEqual(set(second["options"]), {"接单","全部报障"})
        third = self.session.reply(second["ticket"], "接单")
        self.assertEqual(third["reason"], "time")
        self.assertFalse(self.h.source.log)
        result = self.session.reply(third["ticket"], "上月环比")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["measure"]["fields"], ["hit","work"])
        self.assertTrue(result["finding"]["reversal"])
        self.assertEqual(len(self.h.source.log), 4)

    def test_forged_choice_and_modified_display_list(self):
        first = self.session.start("上月环比修复比例")
        first["options"].append("其他群体")
        result = self.session.reply(first["ticket"], "其他群体")
        self.assertEqual(result["reason"], "invalid_choice")
        self.assertNotIn("ticket",result)
        self.assertFalse(self.h.source.log)

    def test_cross_session_and_superseded_ticket(self):
        first = self.session.start("上月环比修复比例")
        self.assertEqual(self.create().reply(first["ticket"],"接单")["reason"],"stale_clarification")
        self.session.start("修复次数")
        self.assertEqual(self.session.reply(first["ticket"],"接单")["reason"],"stale_clarification")
        self.assertFalse(self.h.source.log)

    def test_scope_change(self):
        first = self.session.start("上月环比修复比例")
        self.h.source.rows[0]["hit"] += 1
        self.assertEqual(self.session.reply(first["ticket"],"接单")["reason"],"authorization_changed")
        self.assertFalse(self.h.source.log)

    def test_expiry_and_calendar_rollover(self):
        first = self.session.start("修复次数")
        self.now = 300
        self.assertEqual(self.session.reply(first["ticket"],"上月同比")["reason"],"context_expired")
        second = self.session.start("修复次数")
        self.today = date(2026,2,1)
        self.assertEqual(self.session.reply(second["ticket"],"上月环比")["reason"],"context_expired")
        self.assertFalse(self.h.source.log)

    def test_concurrent_reply_is_single_use(self):
        first = self.session.start("上月环比修复比例")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.session.reply(first["ticket"],"接单"), range(2)))
        self.assertEqual(sorted(x["status"] for x in results),["abort","verified"])
        self.assertEqual(len(self.h.source.log),4)

    def test_conflicting_period_requires_restatement(self):
        prompt = self.session.start("上月环比还是同比修复次数")
        result = self.session.reply(prompt["ticket"],"上月同比")
        self.assertTrue(result["restate"])
        self.assertNotIn("ticket",result)
        self.assertFalse(self.h.source.log)

    def test_no_retry_on_insufficient_data(self):
        for row in self.h.source.rows:
            row["work"] = 0
        result = self.session.start(self.h.q)
        self.assertEqual(result["reason"], "zero_base")
        self.assertNotIn("ticket",result)
        self.assertEqual(len(self.h.source.log),1)

    def test_unbound_modifiers_require_restatement_before_read(self):
        for q in ("上月环比，没接单的修复比例", "上月环比，未修复次数",
                  "上月环比修复次数，和去年相比呢", "上月环比修复次数，最近三个月呢",
                  "上月环比修复次数，上月是指财务月", "上月环比东区修复次数",
                  "上月环比外包里修复比例", "上月环比修复次数负增长率"):
            with self.subTest(q=q):
                result = self.session.start(q)
                self.assertEqual(result["status"], "clarify")
                self.assertTrue(result.get("restate"))
                self.assertNotIn("ticket", result)
                self.assertFalse(self.h.source.log)

    def test_bound_event_rate_and_implicit_question(self):
        report = self.session.start("上月环比，接单里的修复率有没有下滑？")
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report, self.session.start(self.h.q))
        self.assertEqual(len(self.h.source.log), 8)
