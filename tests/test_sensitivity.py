"""Development checks for one-factor scenario isolation and exact thresholds."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from fractions import Fraction as F
import runpy
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.sensitivity import tools
from scripts.demo_frontier import QUESTIONS,example,session
from scripts.sensitivity_runner import run,session as single_axis_session

WIDE = "共享加8分钟，每组加6分钟，够吗"
ASK = "如果各组用时都增加10%，哪些组合仍能达标"
RESTORE = "再核验原候选"


def ready(*,data=None,initial=QUESTIONS[1],inverse=QUESTIONS[2],proposal=WIDE,mode="candidate",clock=lambda:0,builder=session):
    chat,source = builder(data or example(),mode,clock=clock)
    for text in (QUESTIONS[0],initial,inverse,*QUESTIONS[3:],proposal):
        prior = chat.start(text)
    return chat,source,prior


def outcomes(answer):
    return {tuple(r["groups"]):r for r in answer["sensitivity"]["rows"]}


class SensitivityTests(TestCase):
    def test_all_original_witnesses(self):
        chat,source,prior = ready()
        result = chat.start(ASK)
        rows = outcomes(result)
        self.assertEqual([list(k) for k in rows],prior["proposal"]["plans"])
        self.assertEqual([k for k,r in rows.items() if r["after"]],[("g_b","g_c")])
        self.assertEqual(rows["g_b","g_c"]["threshold"],"200/7")
        self.assertEqual(rows["g_b","g_c"]["usage"],["77/5","77/10"])
        self.assertEqual(rows["g_a","g_d"]["violations"],["group_minutes"])
        self.assertEqual(rows["g_b","g_d"]["bottleneck"],["pool_minutes","group_minutes"])
        self.assertEqual(rows["g_c","g_d"]["threshold"],"0")
        self.assertIn("28.57%","".join(l["text"] for l in result["lines"]))
        self.assertIsNone(result["probability"])
        self.assertFalse(result["applied"])
        self.assertEqual(len(source.log),8)

    def test_rational_boundary_not_display_rounding(self):
        chat,_,_ = ready()
        chat.start(ASK)
        for value,allowed in (("28.57142857",True),("28.57142858",False),("28.57",True)):
            r = chat.start(f"那{value}%呢")
            self.assertEqual(outcomes(r)["g_b","g_c"]["after"],allowed)

    def test_classify_time_and_budget_separately(self):
        chat,_,_ = ready(proposal="共享上限15.4分钟，每组上限10分钟")
        key = ("g_b","g_c")
        demand = outcomes(chat.start(ASK))[key]
        self.assertTrue(demand["after"])
        self.assertEqual(demand["threshold"],"10")
        cut = chat.start("共享上限减少10%")
        self.assertFalse(outcomes(cut)[key]["after"])
        self.assertEqual(outcomes(cut)[key]["threshold"],"-100/11")
        self.assertEqual(outcomes(cut)[key]["usage"],["14","7"])
        self.assertEqual(cut["sensitivity"]["tested"],["693/50","10"])

    def test_exact_equality_and_over(self):
        chat,_,_ = ready(proposal="共享上限17.5分钟，每组上限8.75分钟")
        key = ("g_b","g_c")
        at = outcomes(chat.start("各组耗时增加25%"))[key]
        self.assertTrue(at["after"])
        self.assertEqual(at["bottleneck"],["pool_minutes","group_minutes"])
        self.assertFalse(outcomes(chat.start("那25.0001%呢"))[key]["after"])

    def test_easing_recovers_other_combinations(self):
        chat,_,_ = ready(proposal="共享上限14分钟，每组上限7分钟")
        result = chat.start("各组用时缩短50%")
        self.assertIn("enumerate",result["steps"])
        self.assertEqual(sum(not r["before"] for r in outcomes(result).values()),3)
        self.assertNotIn(("g_a","g_b"),outcomes(result))

    def test_cap_expansion_and_capacity(self):
        data = example()
        data["capacity"] = "cap"
        data["terms"]["cap"] = ["核准调整上限"]
        for r in data["rows"]:
            r["cap"] = 0 if r["group"]=="g_a" else 20
        chat,source,_ = ready(data=data,proposal="共享上限18分钟，每组上限7分钟")
        result = chat.start("每组工时上限增加100%")
        self.assertEqual(len(outcomes(result)),3)
        self.assertNotIn(("g_a","g_d"),outcomes(result))
        self.assertEqual(len(source.log),10)

    def test_named_demand_leaves_other_groups_unchanged(self):
        chat,_,_ = ready()
        result = outcomes(chat.start("只有g_b用时增加20%呢"))
        self.assertEqual(result["g_b","g_c"]["threshold"],"400/7")
        self.assertEqual(result["g_b","g_c"]["usage"],["77/5","42/5"])
        self.assertIsNone(result["g_a","g_d"]["threshold"])
        self.assertTrue(result["g_a","g_d"]["after"])
        self.assertEqual(chat.start("只有g_x用时增加10%")["reason"],"sensitivity_group")

    def test_no_change_to_baseline_or_previous_candidate(self):
        chat,_,prior = ready()
        plan = deepcopy(chat._plan)
        first = chat.start(ASK)
        self.assertEqual(first,chat.start("那10%呢"))
        self.assertFalse(any(r["after"] for r in outcomes(chat.start("那30%呢")).values()))
        self.assertTrue(all(r["after"] for r in outcomes(chat.start("那0%呢")).values()))
        self.assertEqual(chat.start(RESTORE),prior)
        self.assertEqual(chat._plan,plan)
        chat.start(ASK)
        self.assertEqual(chat.start("共享再加1分钟呢")["proposal"]["candidate"],["19","11"])

    def test_previous_result_is_not_authority(self):
        chat,_,prior = ready()
        prior["proposal"]["plans"].clear()
        answer = chat.start(ASK)
        answer["sensitivity"]["rows"].clear()
        self.assertEqual(len(outcomes(chat.start(ASK))),4)
        restored = chat.start(RESTORE)
        self.assertEqual(len(restored["proposal"]["plans"]),4)
        restored["target"].clear()
        self.assertTrue(chat.start(RESTORE)["target"])

    def test_clarifications_retain_candidate(self):
        # The frozen v13 parser accepts only one percentage. v14 verifies
        # both coordinates and independently retains the ambiguous controls.
        chat,_,prior = ready(builder=single_axis_session)
        for q,code in [("如果增加10%会怎样","axis"),("各组耗时增加一点","amount"),
                       ("成功概率是多少","probability"),("每组用时10%","direction"),
                       ("各组用时减少110%","amount"),("每组耗时增加10%并取消次数限制","axis"),
                       ("每组耗时增加10%共享上限降低20%","amount")]:
            r = chat.start(q)
            self.assertEqual((r["status"],r["reason"]),("clarify","sensitivity_"+code),q)
            self.assertNotIn("sensitivity",r)
        self.assertEqual(chat.start(RESTORE),prior)

    def test_budget_head_and_fixed_conditions(self):
        chat,_,prior = ready()
        for text,axis in [("如果每组用时上限增加10%呢","group_minutes"),
                          ("共享可用时间下降10%","pool_minutes"),
                          ("如果各组耗时各增加10%，上限不变","demand")]:
            self.assertEqual(chat.start(text)["sensitivity"]["axis"],axis)
        self.assertEqual(chat.start("各组用时偏差不明")["reason"],"sensitivity_amount")
        result = chat.start("哪些组合最稳健")
        self.assertIn("g_b + g_c 可承受的增幅最大","".join(l["text"] for l in result["lines"]))
        self.assertEqual(chat.start(RESTORE),prior)

    def test_worst_case_is_not_a_distribution(self):
        chat,_,_ = ready()
        r = chat.start("各组用时上下浮动10%，最坏情况呢")
        self.assertTrue(r["sensitivity"]["interval"])
        self.assertEqual(outcomes(r),outcomes(chat.start(ASK)))
        self.assertIsNone(r["probability"])
        r = chat.start("共享上限上下浮动10%")
        self.assertEqual(r["sensitivity"]["percent"],"-10")

    def test_clarify_on_unresolved_source_or_missing_evidence(self):
        chat,_,_ = ready(initial="每单要2分钟，"+QUESTIONS[1])
        self.assertEqual(chat.start(ASK)["reason"],"sensitivity_source")
        data = example()
        for r in data["rows"]:
            if r["group"]=="g_a":
                r.update(minutes=0,units=0)
        chat,_,_ = ready(data=data)
        self.assertEqual(chat.start(ASK)["reason"],"sensitivity_evidence")

    def test_retain_numbered_pin(self):
        chat,_,_ = ready(initial="共7分钟，每组上限7分钟，总共最多6次",
                          inverse="保留方案2，再多一组达标最少加多少分钟")
        result = chat.start("各组耗时减少50%")
        self.assertEqual(result["sensitivity"]["pinned"],["g_b"])
        self.assertTrue(outcomes(result))
        self.assertTrue(all("g_b" in groups for groups in outcomes(result)))

    def test_do_not_enlarge_restricted_cohort(self):
        chat,_,_ = ready(proposal="只选g_a和g_d，"+WIDE)
        self.assertEqual(list(outcomes(chat.start("各组耗时减少50%"))),[("g_a","g_d")])

    def test_infeasible_original_can_become_feasible(self):
        chat,_,prior = ready(proposal="共享上限13分钟，每组上限7分钟")
        self.assertEqual(prior["proposal"]["plans"],[])
        self.assertFalse(outcomes(chat.start(ASK)))
        self.assertIn(("g_b","g_c"),outcomes(chat.start("共享上限提高10%")))

    def test_stale_reference_rejected(self):
        chat,_,_ = ready()
        chat.start(ASK)
        chat.start("总工时改为14分钟")
        self.assertEqual(chat.start(RESTORE)["reason"],"sensitivity_context")
        self.assertNotIn("sensitivity",chat.start(ASK))

    def test_guard_at_both_ends(self):
        now = 0
        chat,_,_ = ready(clock=lambda:now)
        chat.start(ASK)
        now = 300
        self.assertEqual(chat.start(RESTORE),dict(status="abort",reason="context_expired"))
        self.assertIsNone(chat._original)
        chat,source,_ = ready()
        original = tools.boundary
        def revoke(*args):
            source.rows.clear()
            return original(*args)
        with patch.object(tools,"boundary",revoke):
            self.assertEqual(chat.start(ASK),dict(status="abort",reason="authorization_changed"))
        self.assertIsNone(chat._previous)
        self.assertIsNone(chat._original)

    def test_concurrent_read_only_stresses(self):
        chat,source,prior = ready()
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(chat.start,[ASK]*10))
        self.assertTrue(all(r==rows[0] for r in rows))
        self.assertEqual(chat.start(RESTORE),prior)
        self.assertEqual(len(source.log),8)

    def test_untrusted_planner_cannot_skip_new_witnesses(self):
        for step in ("execute","reuse"):
            chat,_,_ = ready()
            with patch.object(tools,"propose",return_value=step):
                self.assertEqual(chat.start("各组耗时减少30%"),dict(status="abort",reason="unauthorized_plan"))

    def test_same_upstream_and_less_work_only_when_monotone(self):
        d = dict(example(),turns=[["start",q] for q in (*QUESTIONS,WIDE,ASK,"各组用时缩短20%")])
        a,b = (run(d,m)["answers"] for m in ("fixed","candidate"))
        self.assertEqual(a[:-2],b[:-2])
        self.assertGreater(a[-2]["work"],b[-2]["work"])
        self.assertEqual(a[-2]["sensitivity"],b[-2]["sensitivity"])
        self.assertEqual(a[-1],b[-1])

    def test_independent_forward_substitution(self):
        judge = runpy.run_path("eval/datasets/sensitivity-v13/judge.py")
        c = dict(example(),turns=[["start",q] for q in (*QUESTIONS,WIDE,ASK,RESTORE)])
        key = dict(limits=dict(pool_minutes=10,group_minutes=5,pool_count=6),selected=None,assumption=None,
                   pin=False,totals=[18,11],questions=[dict(clarify=None,axis="demand",interval=False,percent="10"),
                                                      dict(axis="restore")])
        answer = run(c,"candidate")
        self.assertTrue(judge["grade"](c,key,answer,"candidate")["hard"])
        chat,_,_ = ready()
        for axis,phrase in [("demand","各组耗时"),("pool_minutes","共享上限"),("group_minutes","每组上限")]:
            for i in range(-100,101,5):
                request = dict(axis=axis,percent=str(i),interval=False)
                expected = judge["verify"](c,key,request,"candidate")[0]
                text = phrase+("增加" if i>=0 else "降低")+str(abs(i))+"%"
                self.assertEqual(chat.start(text)["sensitivity"],expected)
        for tamper in (lambda r:r["sensitivity"]["rows"].pop(),lambda r:r.update(probability=.9),
                       lambda r:r["sensitivity"]["rows"][0].update(threshold="1"),
                       lambda r:r.update(applied=True),lambda r:r["steps"].clear(),
                       lambda r:r["lines"][0]["sources"].append("fake")):
            changed = deepcopy(answer)
            tamper(changed["answers"][-2])
            self.assertFalse(judge["grade"](c,key,changed,"candidate")["hard"])
