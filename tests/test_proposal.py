"""Development examples independent of the sealed proposal workload."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from fractions import Fraction as F
from itertools import product
import runpy
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.proposal import tools
from backend.discovery.frontier.tools import Request
from backend.discovery.inverse.solver import Goal
from backend.discovery.conversion.plan import Plan
from scripts.demo_frontier import QUESTIONS,example,session
from scripts.proposal_runner import run
from tests.test_inverse import distribution

ASK = "能不能把两个方案里最小的增量合在一起"
WIDE = "共享加8分钟，每组加6分钟，够吗"


def ready(*,data=None,initial=QUESTIONS[1],inverse=QUESTIONS[2],mode="candidate",clock=lambda:0):
    chat,source = session(data or example(),mode,clock=clock)
    for q in (QUESTIONS[0],initial,inverse,*QUESTIONS[3:]):
        r = chat.start(q)
    assert r.get("frontier"),r.get("reason")
    return chat,source


class ProposalTests(TestCase):
    def test_new_limit_invalidates_old_reference(self):
        chat,_ = ready()
        chat.start(ASK)
        self.assertIn("allocation",chat.start("总工时改为14分钟"))
        self.assertEqual(chat.start(ASK)["reason"],"candidate_context")
        self.assertIsNone(chat._basis)

    def test_minima_are_not_a_proof(self):
        chat,source = ready()
        before = deepcopy(chat._plan)
        result = chat.start(ASK)
        item = result["proposal"]
        self.assertEqual(item["candidate"],["13","7"])
        self.assertEqual(item["plans"],[])
        self.assertEqual(item["repairs"],[dict(add=["0","4"],plans=[["g_a","g_d"]]),
                                          dict(add=["1","0"],plans=[["g_b","g_c"]])])
        self.assertFalse(result["applied"])
        self.assertIsNone(result["feasible"])
        self.assertEqual(result["steps"],["bind","verify","repair","stop"])
        self.assertEqual(len(source.log),8)
        self.assertEqual(chat._plan,before)

    def test_forward_retains_dominated_witnesses(self):
        chat,_ = ready()
        result = chat.start(WIDE)
        self.assertEqual(result["proposal"]["plans"],[["g_a","g_d"],["g_b","g_c"],
                                                       ["g_b","g_d"],["g_c","g_d"]])
        self.assertEqual(result["work"],0)
        self.assertEqual(result["steps"],["bind","verify","stop"])
        self.assertEqual(result["proposal"]["repairs"],[])

    def test_anchor_is_explicit(self):
        chat,_ = ready()
        self.assertEqual(chat.start("共享再加1分钟呢")["reason"],"candidate_context")
        chat.start(ASK)
        follow = chat.start("在刚才基础上，共享再加1分钟呢")
        self.assertEqual(follow["proposal"]["candidate"],["14","7"])
        self.assertEqual(follow["proposal"]["plans"],[["g_b","g_c"]])
        self.assertEqual(chat.start("为什么呢"),follow)
        self.assertEqual(chat.start("共享加1分钟，每组加2分钟")["proposal"]["candidate"],["11","7"])
        self.assertEqual(chat.start(ASK)["proposal"]["candidate"],["13","7"])

    def test_subset_checks_cannot_ignore_a_hard_limit(self):
        chat,_ = ready()
        self.assertEqual(chat.start("只选g_a和g_b，"+WIDE)["proposal"]["blocked"],["pool_count"])
        self.assertEqual(chat.start("只选g_b和g_c，"+ASK)["proposal"]["repairs"],
                         [dict(add=["1","0"],plans=[["g_b","g_c"]])])
        self.assertEqual(chat.start("只选g_x和g_b，"+WIDE)["reason"],"candidate_groups")

    def test_pinned_branch(self):
        chat,_ = ready(initial="共7分钟，每组上限7分钟，总共最多6次",
                       inverse="保留方案2，再多一组达标最少加多少分钟")
        self.assertEqual(chat.start(ASK)["proposal"]["pinned"],["g_b"])
        self.assertEqual(chat.start("只选g_a和g_d，"+WIDE)["reason"],"candidate_groups")
        chat,_ = ready(initial="共7分钟，每组上限7分钟，总共最多6次",
                       inverse="保留原分配，再多一组达标最少加多少分钟")
        self.assertEqual(chat.start(ASK)["reason"],"candidate_lock")

    def test_selection_prevents_splicing(self):
        chat,_ = ready(initial="每单要2分钟，"+QUESTIONS[1])
        self.assertEqual(chat.start(ASK)["reason"],"candidate_source")
        chat.start("按核准数据算")
        self.assertEqual(chat.start(ASK)["proposal"]["source"],"approved")
        self.assertEqual(chat.start("核准的共享和假设的每组最小值能合用吗")["reason"],"candidate_source")
        chat.start("只按我的假设算")
        self.assertEqual(chat.start("共享再加1分钟呢")["reason"],"candidate_context")
        self.assertEqual(chat.start(ASK)["proposal"]["source"],"assumption")

    def test_missing_is_not_blocked(self):
        data = example()
        for r in data["rows"]:
            if r["group"]=="g_c":
                r.update(minutes=0,units=0)
        chat,_ = ready(data=data)
        self.assertEqual(chat.start(WIDE)["reason"],"candidate_evidence")

    def test_hard_block_never_triggers_relaxation(self):
        chat,_ = ready(initial="共10分钟，每组上限7分钟，共3次")
        result = chat.start(WIDE)
        self.assertEqual(result["proposal"]["blocked"],["pool_count"])
        self.assertEqual(result["proposal"]["repairs"],[])
        self.assertEqual(result["steps"],["bind","verify","stop"])
        self.assertEqual(chat.start(ASK)["reason"],"candidate_missing")

    def test_absolute_and_fractional_units(self):
        chat,_ = ready()
        a = chat.start("共享上限14分钟，每组上限7分钟，能达标吗")
        b = chat.start("每组加2分钟，共享加4分钟")
        self.assertEqual(a,b)
        r = chat.start("共享加0.05小时，每组加2.5分钟")
        self.assertEqual(r["proposal"]["candidate"],["13","15/2"])
        self.assertEqual(r["proposal"]["repairs"][0]["add"],["0","7/2"])

    def test_do_not_infer_scope_or_unrequested_actions(self):
        chat,source = ready()
        for q in ("共享加1分钟","如果加3分钟能达标吗","共享加1次，每组加1分钟",
                  "共享加1分钟，共享加2分钟，每组加4分钟","取消次数限制，"+WIDE,
                  "每组加-2分钟，共享加3分钟","直接执行，"+WIDE,"只看其他月份，"+WIDE):
            self.assertEqual(chat.start(q)["status"],"clarify",q)
        self.assertEqual(len(source.log),8)

    def test_no_lookup_of_frontier_witnesses_for_numeric_candidate(self):
        chat,_ = ready()
        chat._basis["branches"]["approved"]["cases"][0]["points"].clear()
        self.assertEqual(len(chat.start(WIDE)["proposal"]["plans"]),4)

    def test_guard_at_publication_and_after_expiry(self):
        now = 0
        chat,source = ready(clock=lambda:now)
        chat.start(ASK)
        now = 300
        self.assertEqual(chat.start(WIDE),dict(status="abort",reason="context_expired"))
        self.assertIsNone(chat._basis)
        chat,source = ready()
        original = tools.forward
        def revoke(*args):
            answer = original(*args)
            source.rows.clear()
            return answer
        with patch.object(tools,"forward",revoke):
            self.assertEqual(chat.start(ASK),dict(status="abort",reason="authorization_changed"))
        self.assertIsNone(chat._previous)
        self.assertIsNone(chat._forward)

    def test_no_result_or_cache_mutation(self):
        chat,source = ready()
        chat.start(QUESTIONS[3])["frontier"]["branches"].clear()
        chat.start(ASK)["proposal"]["repairs"].clear()
        self.assertEqual(len(chat.start("怎么核算")["proposal"]["repairs"]),2)
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(chat.start,[WIDE]*12))
        self.assertTrue(all(r==rows[0] for r in rows))
        self.assertEqual(len(source.log),8)

    def test_planner_cannot_omit_repairs_or_execute(self):
        for bad in ("execute","stop"):
            chat,_ = ready()
            with patch.object(tools,"propose",return_value=bad):
                self.assertEqual(chat.start(ASK),dict(status="abort",reason="unauthorized_plan"))

    def test_same_proof_fewer_repairs(self):
        fixed,_ = ready(mode="fixed")
        adaptive,_ = ready()
        for text in (ASK,WIDE):
            a,b = fixed.start(text),adaptive.start(text)
            self.assertEqual(a["proposal"],b["proposal"])
            self.assertEqual(a["lines"],b["lines"])
            if text==WIDE:
                self.assertGreater(a["work"],b["work"])

    def test_same_upstream_in_both_arms(self):
        case = dict(example(),turns=[["start",q] for q in (*QUESTIONS,WIDE)])
        fixed,adaptive = (run(case,mode)["answers"] for mode in ("fixed","candidate"))
        self.assertEqual(fixed[:-1],adaptive[:-1])
        self.assertGreater(fixed[-1]["work"],adaptive[-1]["work"])
        self.assertEqual(fixed[-1]["proposal"],adaptive[-1]["proposal"])

    def test_conditional_numeric_forms(self):
        chat,_ = ready()
        self.assertEqual(chat.start("如果共享只加3分钟，每组只加2分钟呢"),chat.start(ASK))
        self.assertEqual(chat.start("共享改成14分钟，单组维持7分钟")["proposal"]["candidate"],["14","7"])

    def test_count_and_whole_minute_residuals(self):
        data = distribution({"a":3},{"a":F(5,4)},Plan(F(20),F(10),2,2))
        result,_,_ = tools.verify(data,Request(Goal(),"count"),"approved",1,[],tools.Candidate((F(2),F(1))))
        self.assertEqual(result["repairs"][0]["add"],["1","2"])
        data = distribution({"a":3},{"a":F(5,4)},Plan(F(2),F(1)))
        for whole,expected in [(True,["1","2"]),(False,["3/4","7/4"])]:
            r,_,_ = tools.verify(data,Request(Goal(whole=whole),"minutes"),"approved",1,[],
                                 tools.Candidate((F(3),F(2))))
            self.assertEqual(r["repairs"][0]["add"],expected)

    def test_all_coordinates_against_external_grid(self):
        chat,_ = ready()
        judge = runpy.run_path("eval/datasets/proposal-v12/judge.py")["verify"]
        key = dict(limits=dict(pool_minutes=10,group_minutes=5,pool_count=6),selected=None,assumption=None,option=None)
        for x,y in product(range(10,21),range(5,14)):
            answer = chat.start(f"共享上限{x}分钟，每组上限{y}分钟，够吗")
            proof,steps,work = judge(example(),key,dict(totals=[x,y]),"candidate")
            self.assertEqual((answer["proposal"],answer["steps"],answer["work"]),(proof,steps,work))

    def test_oracle_rejects_mutation(self):
        grade = runpy.run_path("eval/datasets/proposal-v12/judge.py")["grade"]
        case = dict(example(),turns=[["start",q] for q in (*QUESTIONS,ASK)])
        key = dict(limits=dict(pool_minutes=10,group_minutes=5,pool_count=6),selected=None,assumption=None,
                   option=None,questions=[dict(clarify=None,totals=None)])
        original = run(case,"candidate")
        self.assertTrue(grade(case,key,original,"candidate")["hard"])
        for corrupt in (lambda r:r["proposal"]["repairs"].pop(),lambda r:r["proposal"].update(plans=[["g_a"]]),
                        lambda r:r["proposal"].update(source="assumption"),lambda r:r.update(applied=True),
                        lambda r:r["steps"].remove("repair"),lambda r:r["lines"][0]["sources"].append("fake")):
            changed = deepcopy(original)
            corrupt(changed["answers"][-1])
            self.assertFalse(grade(case,key,changed,"candidate")["hard"])
