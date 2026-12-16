"""Joint stress controls independent of the sealed evaluation draw."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import product
import runpy
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.joint import tools
from scripts.demo_frontier import QUESTIONS,example,session
from scripts.joint_runner import run
from tests.test_sensitivity import ASK,WIDE,RESTORE

BOTH = "各组用时增加10%，同时共享工时减少10%"
SHORT = "只说最稳的方案和原因"
DETAIL = "展开复核"


def ready(*,initial=QUESTIONS[1],inverse=QUESTIONS[2],proposal=WIDE,clock=lambda:0,mode="candidate"):
    chat,source = session(example(),mode,clock=clock)
    for text in (QUESTIONS[0],initial,inverse,*QUESTIONS[3:],proposal):
        original = chat.start(text)
    return chat,source,original


def outcome(answer,*groups):
    return next(r for r in answer["joint"]["rows"] if r["groups"]==list(groups))


def printed(answer):
    return "".join(l["text"] for l in answer["lines"])


class JointTests(TestCase):
    def test_demo_and_replay(self):
        chat,source,original = ready()
        result = chat.start(BOTH)
        self.assertEqual(result["joint"]["leaders"],[["g_b","g_c"]])
        self.assertEqual(result["joint"]["tested"],["81/5","11"])
        winner = outcome(result,"g_b","g_c")
        self.assertEqual(winner["headroom"],"400/77")
        self.assertEqual(winner["usage"],["77/5","77/10"])
        self.assertEqual(winner["binding"],["pool_minutes"])
        self.assertEqual(outcome(result,"g_b","g_d")["flips"],[["demand"],["pool_minutes"]])
        self.assertEqual(len(result["joint"]["rows"]),4)
        self.assertEqual(chat.start(RESTORE),original)
        self.assertEqual(len(source.log),8)

    def test_brief_first_without_changes(self):
        chat,_,_ = ready()
        first = chat.start(SHORT)
        self.assertEqual(first["joint"]["delta"],["0","0","0"])
        self.assertEqual(first["view"],"brief")
        self.assertIn("28.57%",printed(first))
        self.assertIn("18÷14",printed(first))
        self.assertLessEqual(len(printed(first)),220)

    def test_adaptive_views_and_mutation(self):
        chat,_,_ = ready()
        result = chat.start(BOTH)
        short = chat.start(SHORT)
        self.assertIn("16.2÷15.4",printed(short))
        self.assertIn("5.19%",printed(short))
        short["joint"]["leaders"].clear()
        detail = chat.start(DETAIL)
        self.assertEqual(detail["joint"],result["joint"])
        self.assertEqual(detail["work"],0)
        self.assertIn("18×0.9=16.2",printed(detail))
        self.assertIn("只改用时或只改共享上限",printed(detail))
        self.assertLess(len(printed(short)),len(printed(detail)))

    def test_clauses_without_separator_and_legacy_clarifications(self):
        chat,_,original = ready()
        for text,code in [("如果增加10%会怎样","axis"),("各组耗时增加一点","amount"),
                          ("成功概率是多少","probability"),("每组用时10%","direction"),
                          ("各组用时减少110%","amount"),("每组耗时增加10%并取消次数限制","axis")]:
            result = chat.start(text)
            self.assertEqual((result["status"],result["reason"]),("clarify","sensitivity_"+code))
        result = chat.start("每组耗时增加10%共享上限降低20%")
        self.assertEqual(result["joint"]["tested"],["72/5","11"])
        self.assertEqual(result["joint"]["leaders"],[])
        self.assertEqual(chat.start(RESTORE),original)

    def test_edit_and_conflict_preserve_reference(self):
        chat,_,original = ready()
        first = chat.start(BOTH)
        self.assertEqual(chat.start("用时增加2%，用时增加3%")["reason"],"joint_conflict")
        self.assertEqual(chat.start(DETAIL)["joint"],first["joint"])
        change = chat.start("更正，共享工时改为增加5%")
        self.assertEqual(change["joint"]["delta"],["10","5","0"])
        self.assertEqual(change["joint"]["tested"],["189/10","11"])
        self.assertEqual(chat.start("用时改为减少10%，其余不变")["joint"]["delta"],["-10","5","0"])
        self.assertEqual(chat.start(RESTORE),original)
        self.assertEqual(chat.start(SHORT)["joint"]["delta"],["0","0","0"])

    def test_new_complete_scenario_resets_omitted_coordinates(self):
        chat,_,_ = ready()
        chat.start("用时增加10%，共享上限增加10%，每组上限减少10%")
        self.assertEqual(chat.start(BOTH)["joint"]["delta"],["10","-10","0"])
        self.assertEqual(chat.start("共享上限下降10%，各组耗时上涨10%")["work"],0)

    def test_prior_single_axis_transfers_if_unambiguous(self):
        chat,_,_ = ready()
        chat.start(ASK)
        self.assertEqual(chat.start(SHORT)["joint"]["delta"],["10","0","0"])
        self.assertEqual(chat.start("只有g_a用时增加10%")["sensitivity"]["group"],"g_a")
        self.assertEqual(chat.start(SHORT)["reason"],"joint_reference")

    def test_independent_view_and_restricted_range(self):
        chat,_,prior = ready()
        chat.start(BOTH)
        interval = chat.start("各组用时上下浮动10%，最坏情况呢")
        self.assertTrue(interval["sensitivity"]["interval"])
        self.assertEqual(chat.start(SHORT)["reason"],"joint_reference")
        self.assertEqual(chat.start(RESTORE),prior)

    def test_synergy_requires_both_switches(self):
        chat,_,_ = ready()
        r = chat.start("用时增加20%，共享上限减少10%")
        self.assertEqual(outcome(r,"g_b","g_c")["flips"],[["demand","pool_minutes"]])
        self.assertIn("无解",printed(r))

    def test_easing_finds_new_groups(self):
        chat,_,original = ready(proposal="共享上限14分钟，每组上限7分钟")
        result = chat.start("用时下降40%，共享上限降低10%")
        self.assertIn("enumerate",result["steps"])
        self.assertEqual(len(original["proposal"]["plans"]),1)
        self.assertEqual(sum(not r["before"] for r in result["joint"]["rows"]),3)
        self.assertEqual(chat.start(RESTORE),original)

    def test_mixed_monotone_stress_can_reuse(self):
        chat,_,original = ready()
        answer = chat.start("共享上限增加10%，用时增加10%，每组上限增加10%")
        self.assertIn("reuse",answer["steps"])
        self.assertEqual([r["groups"] for r in answer["joint"]["rows"] if r["after"]],original["proposal"]["plans"])
        self.assertEqual(outcome(answer,"g_a","g_d")["headroom"],"0")

    def test_tied_leaders_not_forced(self):
        chat,_,_ = ready(initial="每单要1分钟，共3分钟，每组最多2分钟，共6次，按假设算",
                       inverse="要让新增达标组达到两组，至少加多少分钟",
                       proposal="共享上限6分钟，每组上限6分钟")
        best = chat.start(SHORT)
        self.assertEqual(best["joint"]["leaders"],[["g_b","g_d"],["g_c","g_d"]])
        self.assertIn("并列最稳",printed(best))

    def test_zero_demand_has_no_finite_threshold(self):
        chat,_,_ = ready()
        r = chat.start("用时减少100%，共享上限减少100%")
        self.assertIn("enumerate",r["steps"])
        self.assertTrue(r["joint"]["leaders"])
        self.assertTrue(all(x["headroom"] is None for x in r["joint"]["rows"]))
        self.assertNotIn("÷0",printed(r))

    def test_restrictions_and_pins(self):
        chat,_,_ = ready(proposal="只选g_b和g_c，"+WIDE)
        trial = chat.start("共享上限增加50%，用时下降40%")
        self.assertEqual(len(trial["joint"]["rows"]),1)
        chat,_,_ = ready(initial="共7分钟，每组上限7分钟，总共最多6次",
                         inverse="保留方案2，再多一组达标最少加多少分钟")
        trial = chat.start("共享上限增加50%，用时下降40%")
        self.assertEqual(trial["joint"]["pinned"],["g_b"])
        self.assertTrue(all("g_b" in r["groups"] for r in trial["joint"]["rows"]))

    def test_no_unknown_source_unbound_dimension_or_negative_capacity(self):
        chat,_,_ = ready(initial="每单要2分钟，"+QUESTIONS[1])
        self.assertEqual(chat.start(BOTH)["reason"],"sensitivity_source")
        chat,_,_ = ready()
        for q in ("共享增加10%，其他增加10%","用时减少120%，共享上限增加10%",
                  "用时增加10%，共享减少10%，不管次数限制","成功概率呢，"+BOTH,
                  "核准用时增加10%，共享上限减少20%"):
            self.assertEqual(chat.start(q)["status"],"clarify",q)

    def test_editing_real_limit_invalidates_projections(self):
        chat,_,_ = ready()
        chat.start(BOTH)
        self.assertIn("allocation",chat.start("总工时改为14分钟"))
        self.assertIsNone(chat._cache_joint)
        self.assertNotIn("joint",chat.start(DETAIL))

    def test_postcheck_and_redisplay_revocation(self):
        chat,source,_ = ready()
        chat.start(BOTH)
        source.rows.clear()
        self.assertEqual(chat.start(SHORT),dict(status="abort",reason="authorization_changed"))
        self.assertIsNone(chat._cache_joint)
        chat,source,_ = ready()
        original = tools.evaluate
        def revoke(*args):
            row = original(*args)
            source.rows.clear()
            return row
        with patch.object(tools,"evaluate",revoke):
            self.assertEqual(chat.start(BOTH),dict(status="abort",reason="authorization_changed"))
        self.assertIsNone(chat._original)

    def test_expiry_and_concurrent_views(self):
        now = 0
        chat,source,_ = ready(clock=lambda:now)
        prior = chat.start(BOTH)
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(chat.start,[SHORT,DETAIL]*5))
        self.assertTrue(all(r["joint"]==prior["joint"] and r["work"]==0 for r in rows))
        self.assertEqual(len(source.log),8)
        now = 300
        self.assertEqual(chat.start(DETAIL),dict(status="abort",reason="context_expired"))

    def test_untrusted_tool_selection(self):
        for action in ("write","redisplay","reuse"):
            chat,_,_ = ready()
            with patch.object(tools,"propose",return_value=action):
                r = chat.start("用时下降20%，共享上限提高10%")
                self.assertEqual(r,dict(status="abort",reason="unauthorized_plan"))

    def test_exhaustive_switch_oracle(self):
        judge = runpy.run_path("eval/datasets/joint-v14/judge.py")
        key = dict(limits=dict(pool_minutes=10,group_minutes=5,pool_count=6),selected=None,assumption=None,
                   pin=False,totals=[18,11])
        chat,_,_ = ready()
        for delta in product((-50,0,10,20),repeat=3):
            expected = judge["verify"](example(),key,dict(delta=delta),"fixed",None)[0]
            text = "，".join(name+("增加" if x>=0 else "减少")+str(abs(x))+"%"
                            for name,x in zip(("用时","共享上限","逐组上限"),delta))
            self.assertEqual(chat.start(text)["joint"],expected,delta)

    def test_judge_tampering_and_upstream_identity(self):
        grade = runpy.run_path("eval/datasets/joint-v14/judge.py")["grade"]
        c = dict(example(),turns=[["start",q] for q in (*QUESTIONS,WIDE,BOTH,SHORT,DETAIL,RESTORE)])
        k = dict(limits=dict(pool_minutes=10,group_minutes=5,pool_count=6),selected=None,assumption=None,
                 pin=False,totals=[18,11],questions=[dict(clarify=None,view=v,delta=[10,-10,0])
                                                   for v in ("summary","brief","detail","restore")])
        a,b = (run(c,m) for m in ("fixed","candidate"))
        self.assertEqual(a["answers"][:-4],b["answers"][:-4])
        self.assertTrue(grade(c,k,b,"candidate")["hard"])
        for corrupt in (lambda r:r["joint"]["rows"].pop(),lambda r:r["joint"].update(leaders=[]),
                        lambda r:r.update(applied=True),lambda r:r.update(probability=.9),
                        lambda r:r["steps"].clear(),lambda r:r["lines"][0]["sources"].append("fake")):
            changed = deepcopy(b)
            corrupt(changed["answers"][-4])
            self.assertFalse(grade(c,k,changed,"candidate")["hard"])
