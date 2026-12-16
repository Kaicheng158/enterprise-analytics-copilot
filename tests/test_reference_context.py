"""Directed follow-ups, with fresh synthetic sessions for every scenario."""
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase

from tests import test_investigation_dialogue as fixtures
from tests.test_semantic_roles import fresh


class ReferenceTests(TestCase):
    def test_high_relative_to_later_month_is_not_a_rising_timeline(self):
        session,reads=fresh()
        first=session.start("前一个月修复总量比上个月高吗")
        self.assertTrue(first["lines"][0]["comparison"]["matches"])
        for q,valid in [("为什么高",True),("为什么低",False),("为什么高了",True)]:
            with self.subTest(q=q):
                r=session.start(q)
                self.assertEqual(r["explanation"]["kind"]!="false_premise",valid)
                line=r["lines"][0]["text"]
                self.assertLess(line.index("2025-11"),line.index("2025-12"))
                self.assertIn("高12次",line)
                self.assertIn("原因",line)
                self.assertEqual(r["measure"]["delta"],"-12")
                self.assertEqual(len(reads),2)

    def test_reverse_changes_relative_base_and_reuses_evidence(self):
        s,reads=fresh()
        s.start("前一个月接单中修复比例比上月高吗")
        self.assertEqual(s.start("那百分比呢")["lines"][0]["comparison"]["difference"],"1200/19")
        self.assertEqual(s.start("反过来呢")["lines"][0]["comparison"]["difference"],"-1200/31")
        self.assertEqual(s.start("那百分点呢")["lines"][0]["comparison"]["difference"],"-120/11")
        self.assertEqual(len(reads),4)

    def test_rising_timeline_can_be_a_lower_subject(self):
        s,reads=fresh()
        s.start("去年同期修复总量比上个月低吗")
        with ThreadPoolExecutor(max_workers=2) as pool:
            answers=list(pool.map(s.start,["为什么低","为什么低了"]))
        self.assertEqual(answers[0],answers[1])
        self.assertEqual(answers[0]["explanation"]["kind"],"segment")
        self.assertEqual(len(reads),2)
        s.start("按时间顺序看呢")
        self.assertEqual(s.start("为什么上升")["explanation"]["kind"],"segment")
        self.assertEqual(len(reads),2)

    def test_explicit_reference_and_stale_session(self):
        f=fixtures.DialogueTests()
        f.setUp()
        s=f.session
        s.start("前一个月修复总量比上个月高吗")
        self.assertEqual(s.start("以上月为基准")["lines"][0]["comparison"]["difference"],"12")
        self.assertEqual(s.start("以前一个月为基准")["lines"][0]["comparison"]["difference"],"-12")
        self.assertEqual(s.start("以本月为基准")["status"],"clarify")
        self.assertEqual(s.start("为什么低")["status"],"clarify")
        s.start("上月同比修复次数")
        f.now=300
        self.assertEqual(s.start("反过来呢")["reason"],"context_expired")

    def test_explicit_month_overrides_inherited_reference_and_cue(self):
        s,reads=fresh()
        s.start("前一个月修复总量比上月低吗")
        r=s.start("那为什么会更高呢")
        self.assertIn("高12次",r["lines"][0]["text"])
        self.assertNotIn("不是，",r["lines"][0]["text"])
        self.assertEqual(s.start("为什么上月更低")["explanation"]["kind"],"segment")
        self.assertFalse(s.start("那高吗")["lines"][0]["comparison"]["matches"])
        self.assertTrue(s.start("前一个月更高吗")["lines"][0]["comparison"]["matches"])
        self.assertEqual(s.start("按时间顺序为什么下降")["explanation"]["kind"],"segment")
        self.assertEqual(len(reads),2)

    def test_drill_cache_stays_immutable_when_reversing(self):
        s,reads=fresh()
        s.start("前一个月修复总量比上月高吗")
        first=s.start("为什么高")
        first["lines"][0]["text"]="forged"
        first["measure"]["delta"]="999"
        newer=s.start("反过来呢")
        self.assertEqual(newer["measure"]["delta"],"-12")
        second=s.start("为什么低")
        self.assertNotIn("forged",str(second))
        self.assertIn("2025-12",second["lines"][1]["text"])
        self.assertEqual(len(reads),2)
