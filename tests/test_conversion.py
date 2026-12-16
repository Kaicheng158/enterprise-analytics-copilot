"""Development-only conversion tests. No held-out inputs or private answer keys."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction as F
from itertools import product
import runpy
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.conversion import ConversionDialogue,Effort
from backend.discovery.conversion.plan import Plan,solve
from backend.discovery.core import Stop
from scripts.conversion_runner import run
from scripts.demo_decision import example
from tests.test_resources import different
from tests.test_targets import INITIAL,started


QUESTION = "每单要2小时，共10小时，哪个组能达标"


def evidence():
    data = different()
    data.update(effort=["time_sum","volume"],capacity="cap")
    data["terms"].update(time_sum=["作业分钟"],volume=["调整次数"],cap=["容量"])
    for row in data["rows"]:
        row.update(time_sum={"g_a":60,"g_b":40,"g_c":120}[row["group"]],volume=2,cap=9)
    return data


def options(answer,origin="assumption"):
    return answer["allocation"]["variants"][origin]["plans"]


class ConversionTests(TestCase):
    def test_reported_followup_and_correction(self):
        chat,source = started()
        reply = chat.start(QUESTION)
        self.assertEqual(options(reply),[dict(groups=["g_a"],used="600",left="0")])
        self.assertNotIn("approved",reply["allocation"]["variants"])
        self.assertEqual(options(chat.start("总工时改成9小时")),[])
        self.assertEqual(options(chat.start("改成10小时")),options(reply))
        self.assertIsNone(reply["feasible"])
        self.assertFalse(reply["financial"])
        self.assertEqual(len(source.log),4)

    def test_inverse_fraction_without_rounding(self):
        for rate in ("每小时能修复7单","7单/小时"):
            chat,_ = started()
            self.assertEqual(options(chat.start(rate+"，共42.85分钟")),[])
            plan = options(chat.start("共42.86分钟"))[0]
            self.assertEqual((plan["used"],plan["left"]),("300/7","1/350"))

    def test_units_and_event_roles(self):
        for text in ("每修复一单需要2小时","120分钟/单","每次要2.0小时"):
            chat,_ = started()
            self.assertEqual(options(chat.start(text+"，共600分钟"))[0]["used"],"600")
        chat,_ = started()
        self.assertEqual(chat.start("每小时能接单7单，共2小时")["status"],"clarify")

    def test_mixed_constraints_and_ties(self):
        chat,_ = started(different())
        first = chat.start("每次要60分钟，共6小时，每组上限4小时")
        self.assertEqual([p["groups"] for p in options(first)],[["g_a","g_b"],["g_a","g_c"]])
        self.assertEqual(options(chat.start("每组上限3次"))[0]["groups"],["g_a"])
        self.assertEqual(options(chat.start("总共最多1次")),[])
        self.assertEqual(chat.start("改成4小时")["reason"],"ambiguous_limit")
        amended = chat.start("总工时改成7小时")["allocation"]["limits"]
        self.assertEqual(amended,dict(group_minutes="240",pool_minutes="420",pool_count="1",group_count="3"))

    def test_v8_cap_is_not_lost(self):
        chat,_ = started()
        chat.start("最多多修复4单，哪个组能达标")
        next_step = chat.start(QUESTION)
        self.assertEqual(next_step["allocation"]["limits"]["pool_count"],"4")
        self.assertFalse(options(next_step))

    def test_provenance_efficiency_and_selection(self):
        chat,source = started(evidence())
        result = chat.start("共140分钟，每单1小时")
        self.assertEqual(result["reason"],"conflict")
        self.assertEqual(options(result,"approved"),[dict(groups=["g_a","g_b"],used="140",left="0")])
        self.assertEqual(options(result),[dict(groups=["g_a"],used="120",left="20")])
        result["allocation"]["variants"].clear()
        self.assertEqual(chat.start("按核准数据算")["allocation"]["selected"],"approved")
        self.assertEqual(chat.start("只按我的假设算")["allocation"]["selected"],"assumption")
        self.assertEqual(chat.start("每单改成1.5小时")["reason"],"conflict")
        self.assertEqual(len(source.log),10)

    def test_missing_and_zero_exposure(self):
        chat,_ = started()
        self.assertEqual(chat.start("共10小时")["reason"],"conversion")
        self.assertEqual(options(chat.start("每次需2小时"))[0]["used"],"600")
        data = evidence()
        for row in data["rows"]:
            if row["group"]=="g_a":
                row.update(volume=0,time_sum=0)
        chat,_ = started(data)
        result = chat.start("共140分钟")
        self.assertEqual(result["reason"],"incomplete")
        self.assertEqual(result["allocation"]["variants"]["approved"]["unknown"],["g_a"])
        self.assertEqual(options(result,"approved")[0]["groups"],["g_b"])

    def test_server_capacity_is_a_hard_limit(self):
        data = evidence()
        for row in data["rows"]:
            if row["group"]=="g_b":
                row.update(cap=3)
        chat,_ = started(data)
        result = chat.start("共10小时，每次10分钟")
        for origin in ("approved","assumption"):
            self.assertEqual(options(result,origin)[0]["groups"],["g_a","g_c"])

    def test_guard_before_tool_selection(self):
        chat,source = started(evidence())
        for q in ("每次0小时，共10小时","每小时0次，共10小时","共10小时，合计8小时",
                  "共5小时，排除北区","每单-1小时，共10小时","共4小时，每组2.5次",
                  "每次3小时，共10小时，只看g_a","共3小时/分钟"):
            self.assertEqual(chat.start(q)["status"],"clarify",q)
            self.assertEqual(len(source.log),2,q)

    def test_expired_or_revoked_context(self):
        for reason in ("context_expired","authorization_changed"):
            now = 0
            chat,source = started(evidence(),clock=lambda:now)
            chat.start(QUESTION)
            if reason=="authorization_changed":
                source.rows.clear()
            else:
                now = 300
            self.assertEqual(chat.start("总工时改成8小时"),dict(status="abort",reason=reason))
            self.assertIsNone(chat._plan)
            self.assertIsNone(chat._proof)
            self.assertEqual(len(source.log),10)

    def test_inflight_expiry_at_release(self):
        now = 0
        chat,source = started(evidence(),clock=lambda:now)
        read = source.read
        def late(*args):
            nonlocal now
            answer = read(*args)
            if args[:2]==("cap",True):
                now = 300
            return answer
        with patch.object(source,"read",late):
            self.assertEqual(chat.start(QUESTION),dict(status="abort",reason="context_expired"))

    def test_replayed_or_unreconciled_rate_receipt(self):
        for attack in ("replay","totals","alignment"):
            chat,source = started(evidence())
            read = source.read
            def corrupt(*args):
                matrix,ref = read(*args)
                if args[:2]==("time_sum",True):
                    if attack=="replay":
                        ref = source.log[0][2]
                    elif attack=="alignment":
                        matrix["g_d"] = matrix.pop("g_a")
                    else:
                        matrix["g_a"] = (1,2)
                return matrix,ref
            with patch.object(source,"read",corrupt):
                response = chat.start(QUESTION)
                self.assertEqual(response["status"],"abort")
                self.assertEqual(set(response),{"status","reason"})

    def test_evidence_binding(self):
        chat,source = started(evidence())
        for spec in (Effort(chat._target,"done","volume"),Effort(chat._target,"volume","volume"),
                     Effort(replace(chat._target,scope="bad"),"time_sum","volume"),
                     Effort(chat._target,"unapproved","volume")):
            with self.assertRaises(Stop):
                ConversionDialogue(chat._catalog,chat._terms,source,chat._date,
                                   target=chat._target,effort=spec)

    def test_concurrent_reuse(self):
        chat,source = started(evidence())
        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(chat.start,[QUESTION]*8))
        self.assertTrue(all(reply==replies[0] for reply in replies))
        self.assertEqual(len(source.log),10)

    def test_frontier_against_direct_integer_allocation(self):
        rates = {"a":F(2,3),"b":F(3,2),"c":F(5,7)}
        gaps = {"a":1,"b":2,"c":3}
        for shared,local,n,per in product(range(7),range(4),range(7),range(4)):
            plan = Plan(F(shared),F(local),n,per)
            result = solve(plan,gaps,{},rates)
            valid = set()
            for x,y,z in product(range(2),range(3),range(4)):
                used = [F(2*x,3),F(3*y,2),F(5*z,7)]
                if max(used)<=local and sum(used)<=shared and x+y+z<=n and max(x,y,z)<=per:
                    valid.add(tuple(g for g,v in zip("abc",(x,y,z)) if gaps[g]==v))
            expected = {a for a in valid if a and len(a)==max(map(len,valid))}
            self.assertEqual({tuple(p["groups"]) for p in result["plans"]},expected)

    def test_independent_mutations(self):
        grade = runpy.run_path("eval/datasets/conversion-v9/judge.py")["grade"]
        case = dict(evidence(),turns=[["start",INITIAL],["start","每次1小时，共140分钟"]])
        key = [dict(limits={"pool_minutes":"140"},assumption="60",policy=None,issue="conflict")]
        control = run(case,"candidate")
        self.assertTrue(grade(case,key,control)["hard"])
        for mutate in (lambda x:x.update(selected="approved"),lambda x:x["capacity"].clear(),
                       lambda x:x["variants"].pop("assumption"),lambda x:x["need"].update(g_a=0),
                       lambda x:x["variants"]["approved"]["plans"][0].update(left="1"),
                       lambda x:x["limits"].update(pool_minutes="150")):
            changed = deepcopy(control)
            mutate(changed["answers"][1]["allocation"])
            self.assertTrue(grade(case,key,changed)["wrong"])

    def test_demo_two_non_interchangeable_resource_sources(self):
        from scripts.demo_conversion import QUESTIONS,example
        chat,source = started(example())
        conflict = chat.start(QUESTIONS[1])
        self.assertEqual(conflict["reason"],"conflict")
        self.assertEqual(options(conflict,"approved"),[dict(groups=["g_b","g_c"],used="120",left="0")])
        self.assertFalse(options(conflict))
        choice = chat.start(QUESTIONS[2])
        self.assertEqual(choice["allocation"]["selected"],"approved")
        updated = chat.start(QUESTIONS[3])
        self.assertEqual([p["groups"] for p in options(updated,"approved")],[["g_b"],["g_c"]])
        self.assertEqual(updated["allocation"]["selected"],"approved")
        self.assertEqual(chat.start(QUESTIONS[4])["allocation"]["selected"],"assumption")
        self.assertEqual(len(source.log),8)
