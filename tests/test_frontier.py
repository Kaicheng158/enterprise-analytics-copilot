"""Development controls for joint resource authority and minimality."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from fractions import Fraction as F
from itertools import combinations,product
import runpy
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.conversion.plan import Plan
from backend.discovery.frontier import tools
from backend.discovery.frontier.tools import Request,investigate
from backend.discovery.inverse.solver import Goal
from scripts.demo_frontier import example,session,QUESTIONS
from scripts.frontier_runner import run
from tests.test_inverse import distribution


def ready(*,data=None,initial=QUESTIONS[1],inverse=QUESTIONS[2],clock=lambda:0,mode="candidate"):
    chat,source = session(data or example(),mode,clock=clock)
    for text in (QUESTIONS[0],initial,inverse):
        answer = chat.start(text)
    assert "inverse" in answer,answer.get("reason")
    return chat,source


def row(result,origin="approved"):
    return result["frontier"]["branches"][origin]["cases"][0]


class FrontierTests(TestCase):
    def test_joint_only_after_mandate(self):
        chat,source = ready()
        single = chat.start(QUESTIONS[2])
        self.assertEqual(single["inverse"]["branches"]["approved"]["cases"][0]["blockers"],
                         ["group_minutes","pool_count"])
        old = deepcopy(chat._plan)
        for text in ("一起调整上限吗","不能同时提高共享和每组上限","共享和每组上限一起增加并取消次数限制",
                     "共享和每组上限一起调到足够，保证收益","共享次数与每组分钟一起调"):
            self.assertEqual(chat.start(text)["status"],"clarify",text)
        self.assertEqual(chat._plan,old)
        self.assertEqual(len(source.log),8)

    def test_exact_incomparable_minima(self):
        chat,source = ready()
        before = deepcopy(chat._plan)
        answer = chat.start(QUESTIONS[3])
        self.assertEqual(row(answer),dict(pinned=[],points=[
            dict(add=["3","6"],plans=[["g_a","g_d"]]),
            dict(add=["4","2"],plans=[["g_b","g_c"]])],blocked=[],preferred=None))
        self.assertEqual(answer["steps"],["inspect","search","compare","stop"])
        self.assertFalse(answer["applied"])
        self.assertIsNone(answer["feasible"])
        self.assertEqual(chat._plan,before)
        self.assertEqual(len(source.log),8)
        self.assertIn("不能把两项最低值拼用","".join(x["text"] for x in answer["lines"]))

    def test_preference_changes_annotation_only(self):
        chat,_ = ready()
        first = row(chat.start(QUESTIONS[3]))
        for text,choice in zip(QUESTIONS[4:],(["3","6"],["4","2"],None),strict=True):
            current = row(chat.start(text))
            self.assertEqual(current,dict(first,preferred=choice))
        self.assertEqual(chat.start("优先少加共享次数")["reason"],"preference")

    def test_no_implicit_preference(self):
        chat,_ = ready()
        chat.start(QUESTIONS[3])
        self.assertEqual(chat.start("怎么选")["reason"],"preference")
        self.assertEqual(row(chat.start(QUESTIONS[4]))["preferred"],["3","6"])

    def test_source_change_cannot_rebind_numbered_pin(self):
        chat,_ = ready(initial="共7分钟，每组上限7分钟，总共最多6次，每单要1分钟，按核准数据算",
                       inverse="保留方案2，再多一组达标最少加多少分钟")
        before = chat.start(QUESTIONS[3])
        self.assertEqual(chat.start("只按我的假设算")["reason"],"locked_source")
        self.assertEqual(chat.start(QUESTIONS[3]),before)

    def test_new_forward_requires_new_target(self):
        chat,_ = ready()
        chat.start(QUESTIONS[3])
        chat.start("总工时改为14分钟")
        self.assertEqual(chat.start(QUESTIONS[3])["reason"],"missing_goal")
        chat.start(QUESTIONS[2])
        self.assertEqual(row(chat.start(QUESTIONS[3]))["points"][0]["add"],["0","2"])

    def test_source_correction_and_unknown(self):
        chat,source = ready(initial="每单要2分钟，"+QUESTIONS[1])
        both = chat.start(QUESTIONS[3])
        self.assertEqual(both["reason"],"conflict")
        for text,key in [("按核准数据算","approved"),("只按我的假设算","assumption")]:
            self.assertEqual(chat.start(text)["frontier"]["branches"],{key:both["frontier"]["branches"][key]})
        self.assertEqual(len(source.log),8)
        data = example()
        for r in data["rows"]:
            if r["group"]=="g_c":
                r.update(minutes=0,units=0)
        chat,_ = ready(data=data)
        missing = chat.start(QUESTIONS[3])
        self.assertEqual(missing["steps"],["inspect","ask","stop"])
        self.assertEqual(missing["reason"],"incomplete")
        self.assertEqual(missing["frontier"]["branches"]["approved"],dict(unknown=["g_c"]))

    def test_no_solution_has_named_hard_block(self):
        chat,_ = ready(initial="共10分钟，每组上限7分钟，共3次")
        answer = chat.start(QUESTIONS[3])
        self.assertEqual(row(answer)["blocked"],["pool_count"])
        self.assertEqual(answer["steps"],["inspect","search","diagnose","stop"])
        self.assertIn("共享次数","".join(x["text"] for x in answer["lines"]))

    def test_pin_is_not_released(self):
        chat,_ = ready(initial="共7分钟，每组上限7分钟，总共最多6次",
                       inverse="保留方案2，再多一组达标最少加多少分钟")
        item = row(chat.start(QUESTIONS[3]))
        self.assertEqual(item["pinned"],["g_b"])
        self.assertEqual(item["points"],[dict(add=["7","0"],plans=[["g_b","g_c"]])])

    def test_shared_and_group_count_leave_time_fixed(self):
        chat,_ = ready(initial="共14分钟，每组上限10分钟，共3次，每组上限2次",
                       inverse="共享次数还要增加几次才能再多一组达标")
        answer = chat.start("共享次数和每组次数同时提高")
        self.assertEqual(answer["frontier"]["axes"],["pool_count","group_count"])
        self.assertEqual(row(answer)["points"],[dict(add=["0","1"],plans=[["g_b"],["g_c"]])])

    def test_unknown_axis_does_not_create_authority(self):
        chat,_ = ready()
        self.assertEqual(chat.start("共享和每组次数一起调")["reason"],"axes")
        self.assertEqual(chat.start("按收益优先")["status"],"clarify")

    def test_returned_result_is_not_a_commitment(self):
        chat,_ = ready()
        r = chat.start(QUESTIONS[3])
        row(r)["points"].clear()
        r["frontier"]["limits"].clear()
        r["target"].clear()
        after = chat.start("怎么核算")
        self.assertEqual(len(row(after)["points"]),2)
        self.assertEqual(after["target"],["higher",80])
        self.assertEqual(after["frontier"]["limits"]["pool_minutes"],"10")

    def test_single_point_and_ties_skip_comparison(self):
        chat,_ = ready(initial="共10分钟，每组上限5分钟，共6次，每单要1分钟，按假设算")
        # Replace the goal by an explicit one-group target.
        chat.start("要让新增达标组达到一组，至少加多少分钟")
        answer = chat.start(QUESTIONS[3])
        self.assertEqual(answer["steps"],["inspect","search","stop"])
        self.assertEqual(len(row(answer,"assumption")["points"][0]["plans"]),4)

    def test_fixed_and_adaptive_same_visible_fact(self):
        fixed,_ = ready(mode="fixed")
        adaptive,_ = ready()
        a,b = fixed.start(QUESTIONS[3]),adaptive.start(QUESTIONS[3])
        self.assertGreater(len(a.pop("steps")),len(b.pop("steps")))
        self.assertEqual(a,b)

    def test_untrusted_proposal_cannot_skip_dominance_or_write(self):
        for proposal in (("execute",),(),("diagnose",)):
            chat,_ = ready()
            with patch.object(tools,"propose",side_effect=[("search",),proposal]):
                result = chat.start(QUESTIONS[3])
                self.assertEqual(result,dict(status="abort",reason="unauthorized_plan"))
                self.assertIsNone(chat._forward)

    def test_guard_at_publish_and_after_timeout(self):
        now = 0
        chat,source = ready(clock=lambda:now)
        chat.start(QUESTIONS[3])
        now = 300
        self.assertEqual(chat.start(QUESTIONS[4]),dict(status="abort",reason="context_expired"))
        self.assertIsNone(chat._active)
        chat,source = ready()
        original = tools.compare
        def revoke(vectors):
            source.rows.clear()
            return original(vectors)
        with patch.object(tools,"compare",revoke):
            self.assertEqual(chat.start(QUESTIONS[3]),dict(status="abort",reason="authorization_changed"))
        self.assertIsNone(chat._saved)
        self.assertIsNone(chat._forward)

    def test_concurrent_reuse(self):
        chat,source = ready()
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(chat.start,[QUESTIONS[3]]*12))
        self.assertTrue(all(r==rows[0] for r in rows))
        self.assertEqual(len(source.log),8)

    def test_rational_and_whole(self):
        data = distribution({"a":2},{"a":F(4,3)},Plan(F(1),F(2)))
        for whole,delta in [(False,["5/3","2/3"]),(True,["2","1"])]:
            result,_ = investigate(Request(Goal(whole=whole),"minutes"),data)
            self.assertEqual(result["branches"]["approved"]["cases"][0]["points"][0]["add"],delta)

    def test_independent_all_feasible_grid(self):
        gaps = {"a":1,"b":2,"c":2,"d":3}
        rates = {"a":F(5),"b":F(2),"c":F(2),"d":F(1,3)}
        for time,local,events in product(range(0,10,2),range(6),range(7)):
            data = distribution(gaps,rates,Plan(F(time),F(local),events))
            r,_ = investigate(Request(Goal(),"minutes"),data)
            item = r["branches"]["approved"]
            feasible = {}
            for x,y in product(range(15),range(6)):
                witness = [list(s) for s in combinations(gaps,item["goal"])
                           if sum(gaps[g] for g in s)<=events and
                           sum(gaps[g]*rates[g] for g in s)<=time+x and
                           all(gaps[g]*rates[g]<=local+y for g in s)]
                if witness:
                    feasible[x,y] = witness
            points = [dict(add=[str(x),str(y)],plans=plans) for (x,y),plans in feasible.items()
                      if (x-1,y) not in feasible and (x,y-1) not in feasible]
            self.assertEqual(item["cases"][0]["points"],points)

    def test_judge_mutations(self):
        grade = runpy.run_path("eval/datasets/frontier-v11/judge_sources.py")["grade"]
        case = dict(example(),turns=[["start",q] for q in QUESTIONS[:4]])
        key = dict(limits=dict(pool_minutes=10,group_minutes=5,pool_count=6),selected=None,assumption=None,
                   keep=False,option=None,absolute=None,questions=[dict(clarify=False,preference=None)])
        original = run(case,"candidate")
        self.assertTrue(grade(case,key,original,"candidate")["hard"])
        for corrupt in (lambda r:row(r)["points"].pop(),lambda r:row(r).update(preferred=["3","6"]),
                        lambda r:row(r)["points"][0].update(add=["3","2"]),
                        lambda r:r["steps"].remove("compare"),lambda r:r.update(applied=True),
                        lambda r:r["lines"][0]["sources"].append("fake")):
            changed = deepcopy(original)
            corrupt(changed["answers"][-1])
            self.assertFalse(grade(case,key,changed,"candidate")["hard"])
