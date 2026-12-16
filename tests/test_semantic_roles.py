"""Regression witnesses from EAC-SEM-02, independent of evaluation samples."""
from unittest import TestCase

from tests import test_investigation_dialogue as fixtures


def fresh():
    fixture = fixtures.DialogueTests()
    fixture.setUp()
    return fixture.session, fixture.h.source.log


class DirectionTests(TestCase):
    def test_forward_control(self):
        session, log = fresh()
        result = session.start("上月环比接单中修复比例")
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["measure"]["fields"], ["hit", "work"])
        self.assertEqual(len(log), 4)

    def test_reverse_before_any_aggregate(self):
        session, log = fresh()
        result = session.start("上月环比修复中接单比例")
        self.assertEqual((result["status"], len(log)), ("clarify", 0))
        self.assertNotIn("ticket", result)
        self.assertNotIn("measure", result)

    def test_polite_request(self):
        session, log = fresh()
        result = session.start("请帮我看看上个月修复总量环比怎么样")
        self.assertEqual((result["status"], result.get("reason")), ("verified", None))
        self.assertEqual(result["measure"]["fields"], ["hit"])
        self.assertEqual(len(log), 2)

    def test_direction_is_not_the_order_of_the_two_columns(self):
        for wording in ("接单当中修好的比例", "修复在接单里的比例", "修好占接单",
                        "每百个接单里有多少修好", "在接单之中修复的机会"):
            with self.subTest(wording=wording):
                session, log = fresh()
                report = session.start("上月环比" + wording)
                self.assertEqual(report["status"], "verified")
                self.assertEqual(report["measure"]["fields"], ["hit", "work"])
                self.assertEqual([r[:2] for r in log], [
                    ["work", False], ["hit", False], ["hit", True], ["work", True]])

    def test_no_reordering_or_completion_on_conflict(self):
        for wording in ("修好当中接单的比例", "接单在修复里占比", "接单占修复",
                        "每100个修复中有多少接单", "接单和修复比例", "修复中占比",
                        "接单里修复占全部报障的比例", "未修好占接单比例",
                        "修好里接单表现如何", "修好与接单比率", "接单中修复次数",
                        "不要看接单里修好的比例", "请帮忙看一下修复中接单比例"):
            with self.subTest(wording=wording):
                session, log = fresh()
                result = session.start("上月环比" + wording)
                self.assertEqual(result["status"], "clarify")
                self.assertTrue(result.get("restate"))
                self.assertNotIn("ticket", result)
                self.assertFalse(log)

    def test_correction_cancels_old_reply_even_when_new_direction_is_unsafe(self):
        session, log = fresh()
        pending = session.start("上月环比修复比例")
        correction = session.start("上月环比，修好中接单的比例")
        self.assertEqual(correction["status"], "clarify")
        self.assertEqual(session.reply(pending["ticket"], "接单")["reason"], "stale_clarification")
        self.assertFalse(log)
        result = session.start("请帮我查一下上月修复次数同比")
        self.assertEqual(result["measure"]["fields"], ["hit"])
        self.assertEqual(result["periods"], ["2024-12-01", "2025-12-01"])
        self.assertEqual(len(log), 1)

    def test_removed_permission_and_alias_overlap(self):
        from dataclasses import replace
        for kind in ("removed", "overlap", "duplicate"):
            with self.subTest(kind=kind):
                h = fixtures.DialogueTests()
                h.setUp()
                if kind == "removed":
                    h.h.cat = replace(h.h.cat, ratios=(("hit", "all"),))
                elif kind == "overlap":
                    h.h.terms["all"].append("接")
                else:
                    h.h.terms["all"].append("接单")
                res = h.create().start("上月环比，接单里修好占比")
                self.assertEqual(res["status"], "clarify")
                self.assertFalse(h.h.source.log)

    def test_priorities_cannot_extend_permissions(self):
        from dataclasses import replace
        for policy in ("literal", "segment"):
            with self.subTest(policy=policy):
                h = fixtures.DialogueTests()
                h.setUp()
                if policy == "segment":
                    h.h.cat = replace(h.h.cat, allow_mix=False)
                session = h.create()
                session._policy = policy
                result = session.start("上月环比接单里修好占比，若下滑先看构成")
                self.assertEqual(result["status"], "clarify")
                self.assertFalse(h.h.source.log)

    def test_choice_preserves_requested_analysis_with_no_cross_request_carryover(self):
        h = fixtures.DialogueTests()
        h.setUp()
        for row in h.h.source.rows:
            if row["period"] == "2025-12-01":
                row["hit"] = 0
        session = h.create()
        pending = session.start("修复占比上月环比，假如下降先查结构")
        report = session.reply(pending["ticket"], "接单")
        self.assertEqual(report["finding"]["kind"], "composition")
        report = session.start("上月环比，接单中修复的占比")
        self.assertEqual(report["finding"]["kind"], "segment")
        self.assertEqual(len(h.h.source.log), 8)
