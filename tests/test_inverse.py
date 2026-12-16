"""Synthetic development controls, independent of the frozen inverse batch."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from fractions import Fraction as F
from itertools import combinations,product
import runpy
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.conversion.plan import Plan,solve as forward
from backend.discovery.inverse.solver import Goal,solve
from scripts.demo_conversion import example,session,QUESTIONS
from scripts.inverse_runner import run

ASK = "最少还要增加多少分钟才能再多一组达标"


def ready(*,clock=lambda:0,selected=True):
    chat,source = session(example(),clock=clock)
    for text in QUESTIONS[:3 if selected else 2]:
        chat.start(text)
    chat.start("总工时改为119分钟")
    return chat,source


def case(result,source="approved"):
    return result["inverse"]["branches"][source]["cases"][0]


def distribution(gaps,rates,plan,caps=None):
    capacities = caps or {}
    return dict(need=gaps,capacity=capacities,limits=plan.limits(),selected=None,
                variants={"approved":forward(plan,gaps,capacities,rates)})


class InverseTests(TestCase):
    def test_boundary_and_proof(self):
        chat,source = ready()
        r = chat.start(ASK)
        self.assertEqual(case(r),dict(pinned=[],delta="1",solutions=[["g_b","g_c"]],blockers=[]))
        self.assertIn("120 − 119 = 1","".join(x["text"] for x in r["lines"]))
        self.assertIn("每组工时上限 60 分钟",r["lines"][0]["text"])
        self.assertIn("至少 80%",r["lines"][0]["text"])
        self.assertFalse(r["applied"])
        self.assertEqual(len(source.log),8)

    def test_counterfactual_not_applied_or_mutable(self):
        chat,source = ready()
        old = deepcopy(chat._plan)
        r = chat.start(ASK)
        case(r)["solutions"].clear()
        r["target"].clear()
        r["inverse"]["limits"].clear()
        self.assertEqual(chat._plan,old)
        self.assertEqual(case(chat.start("为什么呢"))["delta"],"1")
        self.assertEqual(case(chat.start(ASK))["delta"],"1")
        self.assertEqual(len(source.log),8)

    def test_still_blocked_by_group_cap(self):
        chat,_ = ready()
        chat.start("只按我的假设算")
        r = chat.start(ASK)
        self.assertEqual(case(r,"assumption")["blockers"],["group_minutes"])
        self.assertIsNone(case(r,"assumption")["delta"])
        self.assertIn("每组工时上限","".join(x["text"] for x in r["lines"]))

    def test_conflict_not_silently_selected(self):
        chat,_ = ready(selected=False)
        r = chat.start(ASK)
        self.assertEqual(r["reason"],"conflict")
        self.assertEqual(case(r)["delta"],"1")
        self.assertIsNone(case(r,"assumption")["delta"])

    def test_missing_is_not_impossible(self):
        data = example()
        for row in data["rows"]:
            if row["group"]=="g_b":
                row.update(minutes=0,units=0)
        chat,_ = session(data)
        chat.start(QUESTIONS[0])
        chat.start("共119分钟，每组上限60分钟")
        r = chat.start(ASK)
        self.assertEqual(r["reason"],"incomplete")
        self.assertEqual(r["inverse"]["branches"]["approved"],dict(unknown=["g_b"]))

    def test_preserve_specific_or_compare_original_options(self):
        chat,_ = ready()
        r = chat.start("比较保留原分配和重排，再多一组达标最少加多少分钟")
        rows = r["inverse"]["branches"]["approved"]["cases"]
        self.assertEqual([x["pinned"] for x in rows],[["g_b"],["g_c"]])
        self.assertFalse(r["comparison"]["keep"])
        self.assertEqual(case(chat.start("保留方案2，再多一组达标最少加多少分钟"))["pinned"],["g_c"])
        self.assertEqual(chat.start("保留方案9，再多一组达标最少加多少分钟")["reason"],"option")
        self.assertEqual(chat.start("保留实际分配，再多一组达标最少加多少分钟")["reason"],"actual")

    def test_bind_retention_and_reject_ambiguous_scope(self):
        chat,_ = ready()
        chat.start(ASK)
        self.assertTrue(chat.start("保持原分配")["inverse"]["keep"])
        self.assertFalse(chat.start("重新分配呢")["inverse"]["keep"])
        self.assertTrue(chat.start("原分配不变呢")["inverse"]["keep"])
        self.assertEqual(chat.start("不允许重排，哪些组不达标")["status"],"clarify")
        self.assertEqual(chat.start("保留和重排，再多一组达标最少加几分钟")["reason"],"retention")
        self.assertEqual(chat.start("再多一组至少共需要几分钟")["status"],"clarify")

    def test_reallocation_can_change_bound(self):
        gaps = dict(a=1,b=1,c=1)
        rates = dict(a=F(5),b=F(6),c=F(8))
        allocation = distribution(gaps,rates,Plan(F(10)))
        keep,_ = solve(Goal(keep=True),allocation)
        free,_ = solve(Goal(),allocation)
        self.assertEqual([x["delta"] for x in keep["branches"]["approved"]["cases"]],["1","1","3"])
        self.assertEqual(free["branches"]["approved"]["cases"][0]["delta"],"1")

    def test_whole_minutes_and_exact_fraction(self):
        chat,_ = session(example())
        chat.start(QUESTIONS[0])
        chat.start("每小时7次，共17分钟")
        chat.start("只按我的假设算")
        self.assertEqual(case(chat.start(ASK),"assumption")["delta"],"1/7")
        self.assertEqual(case(chat.start("按整分钟，再多一组达标最少加多少分钟"),"assumption")["delta"],"1")

    def test_forward_correction_after_inverse(self):
        chat,_ = ready()
        chat.start(ASK)
        changed = chat.start("每组上限改成80分钟")
        self.assertEqual(changed["allocation"]["limits"]["group_minutes"],"80")
        self.assertEqual(case(chat.start(ASK))["delta"],"1")
        chat.start("总工时改成120分钟")
        self.assertEqual(case(chat.start(ASK))["blockers"],["group_minutes"])

    def test_absolute_targets_and_zero_increment(self):
        chat,_ = ready()
        self.assertEqual(case(chat.start("要让新增达标组达到一组，至少加多少分钟"))["delta"],"0")
        self.assertEqual(case(chat.start("让所有组都达标，至少加多少分钟"))["blockers"],["group_minutes"])
        self.assertEqual(case(chat.start("再多三组达标最少加多少分钟"))["blockers"],["groups"])

    def test_unbound_conditions_cannot_change_scope(self):
        chat,source = ready()
        for q in ("排除一个组再多一组达标最少加多少分钟","共享和每组再多一组达标最少加多少分钟",
                  "只算东区再多一组达标最少加多少分钟","还要增加几次才能再多一组达标"):
            self.assertEqual(chat.start(q)["status"],"clarify",q)
        self.assertEqual(len(source.log),8)

    def test_scope_invalidated_at_publication(self):
        chat,source = ready()
        original = chat._reverse
        def revoke(goal):
            report = original(goal)
            source.rows.clear()
            return report
        with patch.object(chat,"_reverse",revoke):
            self.assertEqual(chat.start(ASK),dict(status="abort",reason="authorization_changed"))
        self.assertIsNone(chat._forward)
        self.assertIsNone(chat._saved)

    def test_deadline_and_cache_isolation(self):
        now = 0
        chat,_ = ready(clock=lambda:now)
        now = 300
        self.assertEqual(chat.start(ASK),dict(status="abort",reason="context_expired"))
        self.assertIsNone(chat._forward)
        other,_ = session(example())
        self.assertNotIn("inverse",other.start(ASK))

    def test_concurrent_read_only(self):
        chat,source = ready()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(chat.start,[ASK]*10))
        self.assertTrue(all(r==results[0] for r in results))
        self.assertEqual(len(source.log),8)

    def test_each_upper_bound_against_forward_feasibility(self):
        gaps = {"a":2,"b":1,"c":3}
        rates = {"a":F(1),"b":F(2),"c":F(1)}
        for minutes,per,events,local in product(range(6),range(4),range(5),range(4)):
            plan = Plan(F(minutes),F(per),events,local)
            data = distribution(gaps,rates,plan)
            for dimension in data["limits"]:
                result,_ = solve(Goal(dimension),data)
                row = result["branches"]["approved"]
                best = row["cases"][0]
                expected = []
                for delta in range(8):
                    limits = vars(plan).copy()
                    limits[dimension] += delta
                    # A local cap can unlock multiple groups at once. Evaluate each
                    # target set, even when the full forward optimum skips that size.
                    for subset in combinations(gaps,row["goal"]):
                        restricted = {g:gaps[g] for g in subset}
                        plans = forward(Plan(**limits),restricted,{},rates)["plans"]
                        if plans and len(plans[0]["groups"])==row["goal"]:
                            expected.append(list(subset))
                    if expected:
                        break
                self.assertEqual(best["delta"],str(delta) if expected else None)
                self.assertEqual(best["solutions"],expected)

    def test_independent_judge_mutations(self):
        judge = runpy.run_path("eval/datasets/inverse-v10/judge.py")["grade"]
        data = dict(example(),capacity=None,turns=[["start",q] for q in (
            QUESTIONS[0],"共119分钟，每组最多60分钟",ASK)])
        key = dict(limits={"pool_minutes":119,"group_minutes":60},assumption=None,selected=None,
                   questions=[dict(resource="pool_minutes",keep=False,absolute=None)])
        result = run(data,"candidate")
        self.assertTrue(judge(data,key,result)["hard"])
        for corrupt in (lambda r:case(r).update(delta="2"),lambda r:case(r).update(delta="0"),
                        lambda r:case(r)["solutions"].clear(),lambda r:r.update(applied=True),
                        lambda r:r["inverse"].update(keep=True),lambda r:r["lines"][0]["sources"].append("fake")):
            changed = deepcopy(result)
            corrupt(changed["answers"][-1])
            self.assertEqual(judge(data,key,changed)["wrong"],1)
