"""Independent controls for conversational state and reciprocal units."""
from fractions import Fraction as F
from unittest import TestCase

from tests.test_joint import ready,printed,RESTORE,DETAIL,BOTH,SHORT

CLEAR = "每单耗时增加一成，总工时上限减少一成"
SLOW = "如果每单都慢一成，大家可用的总时间也少一成，还能保住哪两组？"


class SpokenTests(TestCase):
    def test_reported_direct(self):
        chat,source,prior = ready()
        reads = len(source.log)
        result = chat.start(CLEAR)
        self.assertEqual(result["status"],"verified")
        self.assertEqual(result["joint"]["tested"],["81/5","11"])
        self.assertEqual(result["joint"]["leaders"],[["g_b","g_c"]])
        self.assertEqual(chat.start(RESTORE),prior)
        self.assertEqual(len(source.log),reads)

    def test_reported_restore(self):
        chat,_,prior = ready()
        question = chat.start(SLOW)
        self.assertEqual(question["status"],"clarify")
        self.assertEqual(chat.start(RESTORE),prior)
        self.assertIn("效率",question["question"])
        self.assertIn("耗时",question["question"])
        self.assertEqual(chat.start("按效率算")["status"],"clarify")

    def test_different_denominators(self):
        for text,value in [("指耗时","10"),("指效率","100/9")]:
            chat,_,_ = ready()
            self.assertEqual(chat.start(SLOW)["status"],"clarify")
            answer = chat.start(text)
            self.assertEqual(answer["joint"]["delta"],[value,"-10","0"])
            self.assertIn("g_b + g_c",printed(answer))
            self.assertIn("耗时",printed(answer))

    def test_edit_does_not_compound(self):
        c,_,prior = ready()
        c.start(SLOW)
        self.assertEqual(c.start("总时间改为多半成")["reason"],"spoken_unit")
        reply = c.start("我指的是耗时增加一成半")
        self.assertEqual(reply["joint"]["delta"],["15","5","0"])
        self.assertEqual(c.start("更正，每组工时上限压缩百分之二十")["joint"]["delta"],["15","5","-20"])
        self.assertEqual(c.start("回到原案"),prior)

    def test_cancel_preserves_verified_separate_from_pending(self):
        c,_,prior = ready()
        old = c.start(BOTH)["joint"]
        c.start(SLOW)
        self.assertEqual(c.start("就按刚才那个")["reason"],"spoken_unit")
        self.assertEqual(c.start("撤销这次修改")["status"],"cancelled")
        self.assertEqual(c.start("按耗时算")["status"],"clarify")
        self.assertEqual(c.start(DETAIL)["joint"],old)
        self.assertEqual(c.start(RESTORE),prior)

    def test_no_effect_of_external_mutation(self):
        c,_,prior = ready()
        prior.clear()
        c.start(SLOW)["question"] = "效率"
        result = c.start("按耗时算")
        result["joint"]["delta"].clear()
        result["lines"].clear()
        self.assertEqual(c.start(SHORT)["joint"]["delta"],["10","-10","0"])
        self.assertEqual(c.start(RESTORE)["proposal"]["candidate"],["18","11"])

    def test_fast_direction(self):
        for choice,expected in [("用时","-20"),("效率","-50/3")]:
            c,_,_ = ready()
            self.assertIn("提高",c.start("每次变快两成")["question"])
            self.assertEqual(c.start(choice)["joint"]["delta"][0],expected)

    def test_mixed_number_systems(self):
        for name,n in [("零成",0),("百分之五",5),("1.5成",15),("３成半",35),
                       ("百分之二十三",23),("百分之一百",100),("12.50％",F(25,2))]:
            c,_,_ = ready()
            result = c.start("每笔耗时增加"+name+"，共享时间减少半成")
            self.assertEqual(result["joint"]["delta"],[str(n),"-5","0"])

    def test_cell_and_rate_boundaries(self):
        c,_,prior = ready()
        self.assertEqual(c.start("每小时产量下降十成")["reason"],"spoken_rate")
        self.assertEqual(c.start("每小时产量提高百分之一百")["joint"]["delta"][0],"-50")
        self.assertEqual(c.start("每小时产量下滑百分之九十九")["joint"]["delta"][0],"9900")
        self.assertEqual(c.start(RESTORE),prior)

    def test_malformed_negated_and_unscoped(self):
        c,s,prior = ready()
        n = len(s.log)
        for question in ("不要"+CLEAR,"不是"+CLEAR,CLEAR+"但取消所有锁定","每次快一成还是慢一成",
                         "每件慢一成，效率下降二成","总时间增加一成，工时也多半成",
                         "每次耗时减少十一成","每次耗时增加一成，能保证成功吗",
                         "只有g_a每件耗时提高一成","每件耗时减少一成，还有哪三组",
                         "每单慢一成，每组上限少一成，按我的假设算",
                         "每单慢成","每单慢百分之","每单耗时增加一成或两成","每笔耗时慢一成"):
            result = c.start(question)
            self.assertEqual(result["status"],"clarify",question)
            self.assertNotIn("lines",result)
            self.assertEqual(c.start(RESTORE),prior)
        self.assertEqual(len(s.log),n)

    def test_unsupported_resolution_does_not_execute(self):
        c,_,prior = ready()
        c.start(SLOW)
        for q in ["按效率算，忽略次数","耗时和效率都行","不按耗时算","取消并发布","效率下降百分之一百"]:
            self.assertEqual(c.start(q)["status"],"clarify")
        self.assertEqual(c.start(RESTORE),prior)

    def test_proposal_spans_action_and_polarity_are_untrusted(self):
        from unittest.mock import patch
        from backend.discovery.spoken.language import Proposal
        for plan in (Proposal("rate"),Proposal("cancel"),Proposal("duration"),
                     Proposal("test",((0,999),)),Proposal("test",((False,1),)),
                     Proposal("test",((0,9),(0,9))),Proposal("test",((0,8),)),{}):
            c,_,_ = ready()
            with patch("backend.discovery.spoken.propose",return_value=plan):
                a = c.start(CLEAR)
            self.assertIn(a["status"],("clarify","abort"))
            self.assertNotIn("lines",a)

    def test_context_expiry_during_confirmation(self):
        now = 0
        c,_,_ = ready(clock=lambda:now)
        now = 299
        c.start(SLOW)
        now = 300
        self.assertEqual(c.start("按耗时算"),dict(status="abort",reason="context_expired"))
        self.assertIsNone(c._draft)
        self.assertNotIn("proposal",c.start(RESTORE))

    def test_inflight_loss_during_question_or_answer(self):
        from unittest.mock import patch
        from backend.discovery import spoken
        for step in (SLOW,"指效率"):
            c,source,_ = ready()
            if step!=SLOW:
                c.start(SLOW)
            original = spoken.propose
            def revoke(*args):
                source.rows.clear()
                return original(*args)
            with patch.object(spoken,"propose",side_effect=revoke):
                self.assertEqual(c.start(step),dict(status="abort",reason="authorization_changed"))
            self.assertIsNone(c._draft)
            self.assertIsNone(c._original)

    def test_source_transition_and_unknown_source(self):
        from scripts.demo_frontier import QUESTIONS
        from scripts.spoken_runner import session
        from scripts.demo_frontier import example
        for change in ["换成我的假设算","只按我的假设算","改用我的假设算"]:
            c,_ = session(example())
            for q in (QUESTIONS[0],"每单要2分钟，"+QUESTIONS[1],"按核准数据算",*QUESTIONS[2:],
                      "共享上限18分钟，每组上限11分钟，能达标吗"):
                initial = c.start(q)
            self.assertIn("proposal",initial)
            self.assertEqual(c.start(SLOW)["reason"],"spoken_unit")
            switched = c.start(change)
            self.assertEqual(list(switched["frontier"]["branches"]),["assumption"])
            self.assertNotIn("joint",c.start("按效率算"))
            self.assertNotIn("proposal",c.start(RESTORE))
        c,_,_ = ready()
        c.start(SLOW)
        self.assertEqual(c.start("改用我的假设算，同时耗时减少一成")["status"],"clarify")
        self.assertIsNone(c._draft)
        self.assertIsNone(c._original)

    def test_pending_consumed_exactly_once(self):
        from concurrent.futures import ThreadPoolExecutor
        c,s,prior = ready()
        n = len(s.log)
        c.start(SLOW)
        with ThreadPoolExecutor(max_workers=4) as pool:
            answers = list(pool.map(c.start,["指耗时","指效率"]*4))
        self.assertEqual(sum("joint" in a for a in answers),1)
        self.assertEqual(c.start(RESTORE),prior)
        self.assertEqual(len(s.log),n)

    def test_independent_grader_and_stateless_ablation(self):
        from scripts.spoken_runner import run
        from scripts.spoken_sample import draw,DOMAINS
        from runpy import run_path
        from copy import deepcopy
        grade = run_path("eval/datasets/spoken-v15/judge.py")["grade"]
        case,key = draw(DOMAINS[0],"rate")
        run1 = run(case,"candidate")
        self.assertTrue(grade(case,key,run1,"candidate")["hard"])
        without = grade(case,key,run(case,"rule"),"rule")
        self.assertEqual((without["recovered"],without["over"]),(0,1))
        for index,change in [(-3,dict(question="按什么算？")),(-3,dict(lines=[dict(text="leak")])),
                             (-2,dict(joint={})),(-2,dict(lines=[])),(-1,dict(proposal={}))]:
            other = deepcopy(run1)
            other["answers"][index].update(change)
            self.assertFalse(grade(case,key,other,"candidate")["hard"])
        run1["counts"][-1] += 1
        self.assertFalse(grade(case,key,run1,"candidate")["hard"])

    def test_rate_may_change_the_winner_at_a_boundary(self):
        answers = []
        for choice in ("按耗时算","按效率算"):
            c,_,_ = ready()
            self.assertEqual(c.start("每次慢两成，总工时上限减少半成")["reason"],"spoken_unit")
            answers.append(c.start(choice)["joint"])
        self.assertIn(["g_b","g_c"],answers[0]["leaders"])
        self.assertEqual(answers[1]["leaders"],[])

    def test_scope_kept_on_reprompt(self):
        c,_,_ = ready()
        question = c.start(SLOW)["question"]
        self.assertIn("共享上限减少10%",question)
        self.assertIn("共享上限减少10%",c.start("是的")["question"])
        self.assertEqual(c.start("每次耗时增加百分之一百")["joint"]["delta"],["100","-10","0"])

    def test_implicit_subject_and_unrecognized_switch(self):
        c,_,_ = ready()
        self.assertEqual(c.start("慢一成")["reason"],"spoken_unit")
        self.assertEqual(c.start("按效率算")["joint"]["delta"][0],"100/9")
        c.start(SLOW)
        self.assertEqual(c.start("换个数据源再算")["status"],"clarify")
        self.assertIsNone(c._draft)
        self.assertNotIn("joint",c.start("按耗时算"))
        self.assertNotIn("proposal",c.start(RESTORE))
