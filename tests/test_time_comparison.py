"""Independent regression witnesses for EAC-SEM-03."""
from unittest import TestCase

from tests.test_semantic_roles import fresh


class ComparisonTests(TestCase):
    def test_question_order_changes_answer_not_timeline(self):
        timelines = []
        for left, right, yes, delta in (("前一个月", "上个月", True, "12"),
                                        ("上个月", "前一个月", False, "-12")):
            with self.subTest(subject=left):
                session, log = fresh()
                report = session.start(f"{left}修复总量比{right}高吗")
                self.assertEqual(report["status"], "verified")
                self.assertEqual(report["measure"]["delta"], "-12")
                self.assertEqual(len(log), 2)
                direct = report["lines"][0]
                self.assertTrue(direct["text"].startswith("是" if yes else "不"), direct["text"])
                self.assertIn("高12次" if yes else "低12次", direct["text"])
                self.assertEqual(direct["comparison"]["difference"], delta)
                self.assertIs(direct["comparison"]["matches"], yes)
                self.assertEqual(direct["sources"], report["measure"]["citations"])
                timelines.append(report["lines"][1:])
        self.assertEqual(len(timelines), 2)
        self.assertEqual(timelines[0], timelines[1])
        self.assertIn("下降12次", timelines[0][0]["text"])

    def test_reference_first_and_neutral_questions(self):
        for question, answer in (("与上月相比，前一个月修复总量更高吗", True),
                                 ("比起前一个月，上个月修复总数更高吗", False),
                                 ("上月修复次数比前一个月高还是低", None),
                                 ("上个月和前一个月修复总量哪个月高", None),
                                 ("上个月和前一个月修复总量差多少", None)):
            with self.subTest(question=question):
                session, _ = fresh()
                result = session.start(question)
                self.assertEqual(result["status"], "verified")
                line = result["lines"][0]
                self.assertIs(line["comparison"]["matches"], answer)
                self.assertIn("高12次" if answer else "低12次", line["text"])
                if answer is None:
                    self.assertTrue(line["text"].startswith("2025-12"))

    def test_wrong_premise_and_numeric_claim(self):
        for q, verdict in (("为什么前一个月修复总量比上月低", False),
                           ("前一个月修复总量比上月高了12次吗", True),
                           ("前一个月修复总量比上月高了13次吗", False)):
            with self.subTest(q=q):
                session, _ = fresh()
                result = session.start(q)
                self.assertEqual(result["status"], "verified")
                line = result["lines"][0]
                self.assertIn("高12次", line["text"])
                self.assertIs(line["comparison"]["matches"], verdict)
                if q.startswith("为什么"):
                    self.assertIn("不足以判断原因", line["text"])

    def test_points_are_not_percent_or_rounded_before_comparison(self):
        session, log = fresh()
        r = session.start("前一个月接单里修复比例比上月高多少个百分点")
        line = r["lines"][0]
        self.assertEqual(line["comparison"]["difference"], "120/11")
        self.assertIn("高约10.9091个百分点", line["text"])
        self.assertEqual(len(log), 4)
        self.assertEqual(r["measure"]["delta"], "-6/55")

    def test_incompatible_units_and_unbound_times_never_read(self):
        for q in ("前一个月修复总量比上个月多几个百分点", "上个月接单里修复比例比前一个月低了几次",
                  "上个月比上月修复总量高吗", "上月修复总量比本月高吗", "上月和前一个月修复次数高吗",
                  "上月环比修复次数比去年同期低吗", "前一个月比上个月修复总量高，还是同比高",
                  "上个月修复次数比前一个月低10%吗", "上月和前一个月修复次数哪个高还是同比"):
            with self.subTest(q=q):
                session, log = fresh()
                self.assertEqual(session.start(q)["status"], "clarify")
                self.assertFalse(log)

    def test_replacement_drops_earlier_question_and_old_ticket(self):
        session, log = fresh()
        ask = session.start("上月修复比例比前一个月高吗")
        self.assertEqual(ask["reason"], "population")
        self.assertFalse(log)
        corrected = session.start("不对，改为前一个月修复总量比上月高吗")
        self.assertTrue(corrected["lines"][0]["comparison"]["matches"])
        self.assertEqual(session.reply(ask["ticket"], "接单")["reason"], "stale_clarification")
        self.assertEqual(len(log), 2)

    def test_baseline_choice_preserves_predicate(self):
        session, log = fresh()
        ask = session.start("上个月修复总量高吗")
        self.assertEqual(ask["reason"], "time")
        self.assertFalse(log)
        result = session.reply(ask["ticket"], "上月同比")
        self.assertEqual(result["lines"][0]["comparison"]["reference"], "2024-12-01")
        self.assertTrue(result["lines"][0]["comparison"]["matches"])
        self.assertEqual(len(log), 1)

    def test_tie_and_tiny_difference(self):
        from tests import test_investigation_dialogue as fixtures
        h = fixtures.DialogueTests()
        h.setUp()
        for row in h.h.source.rows:
            row.update(hit=1, work=10**10)
        question = "前一个月接单中修复比例比上月高吗"
        line = h.session.start(question)["lines"][0]
        self.assertFalse(line["comparison"]["matches"])
        self.assertIn("持平，差额为0个百分点", line["text"])
        line = h.session.start("前一个月接单中修复比例与上月一样吗")["lines"][0]
        self.assertTrue(line["comparison"]["matches"])
        next(row for row in h.h.source.rows if row["period"] == "2025-11-01")["hit"] += 1
        line = h.session.start(question)["lines"][0]
        self.assertTrue(line["comparison"]["matches"])
        self.assertIn("小于0.0001个百分点", line["text"])
        self.assertEqual(line["comparison"]["difference"], "1/200000000")

    def test_rate_predicate_survives_choice_and_revocation(self):
        from tests import test_investigation_dialogue as fixtures
        h = fixtures.DialogueTests()
        h.setUp()
        prompt = "上月修复比例比前一个月下降了多少个百分点"
        pending = h.session.start(prompt)
        self.assertEqual(pending["reason"], "population")
        result = h.session.reply(pending["ticket"], "接单")
        self.assertTrue(result["lines"][0]["comparison"]["matches"])
        self.assertEqual(result["lines"][0]["comparison"]["difference"], "-120/11")
        pending = h.session.start(prompt)
        h.h.source.rows[0]["work"] += 1
        refused = h.session.reply(pending["ticket"], "接单")
        self.assertEqual(refused["reason"], "authorization_changed")
        self.assertNotIn("lines", refused)
        self.assertEqual(len(h.h.source.log), 4)
