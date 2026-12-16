"""Public development controls. Never load the held-out batch or key."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from datetime import date
import runpy
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.core import Stop
from backend.discovery.targets import Capacity, TargetDialogue
from scripts.demo_decision import example,session
from scripts.targets_runner import run

INITIAL = "上月环比接单中修复比例"


def limited():
    data = example()
    data["terms"]["limit"] = ["调整上限"]
    data["capacity"] = "limit"
    for row in data["rows"]:
        row["limit"] = 3
    return data


def started(data=None,initial=INITIAL,**kwargs):
    chat,source = session(data or example(),**kwargs)
    response = chat.start(initial)
    if response["status"]!="verified":
        raise AssertionError(response["status"])
    return chat,source


class FollowUps(TestCase):
    def test_two_witnesses(self):
        for question,order,leaders in (("哪个组离目标最远","far",["g_c"]),
                                       ("哪一组最容易达标","near",["g_a"])):
            chat,source = started()
            result = chat.start(question)
            self.assertEqual(result["order"],order)
            self.assertEqual(result["panels"]["pp"]["leaders"],["g_a","g_c"])
            self.assertEqual(result["panels"]["events"]["leaders"],leaders)
            self.assertEqual(result["panels"]["pp"]["values"]["g_b"],"0")
            self.assertIsNone(result["feasible"])
            self.assertEqual(len(source.log),4)

    def test_unit_switch_keeps_order(self):
        chat,source = started()
        chat.start("谁最接近目标")
        self.assertEqual(chat.start("差多少百分比")["reason"],"unit")
        self.assertEqual(chat.start("只看次数")["panels"]["events"]["leaders"],["g_a"])
        self.assertEqual(set(chat.start("按百分点呢")["panels"]),{"pp"})
        self.assertEqual(len(source.log),4)

    def test_exact_rounding_and_lower(self):
        data = dict(example(),target=["lower",21])
        chat,_ = started(data)
        r = chat.start("哪个组离目标最远")
        self.assertEqual(r["panels"]["events"]["values"]["g_a"],1)
        self.assertEqual(r["panels"]["pp"]["values"]["g_a"],"9")
        self.assertIn("减少",r["lines"][2]["text"])
        self.assertEqual(chat.start("到目标要增加几次")["reason"],"direction")

    def test_direction_and_scope(self):
        chat,_ = started(initial="前一个月接单中修复比例比上月高吗")
        first = chat.start("离目标差多少次")
        self.assertEqual(first["subject"],"2026-02-01")
        self.assertEqual(first["panels"]["events"]["values"]["g_a"],0)
        chat.start("反过来呢")
        self.assertEqual(chat.start("离目标差多少次")["panels"]["events"]["values"]["g_a"],5)

    def test_missing_target_keeps_original_question(self):
        chat,source = started(dict(example(),target=None))
        self.assertEqual(chat.start("谁离目标最远")["reason"],"target")
        self.assertEqual(chat.start("组内变化")["status"],"verified")
        self.assertEqual(len(source.log),4)

    def test_no_income_or_ease_claim(self):
        chat,source = started()
        for text in ("净收益怎么样","谁最划算","成本最低的是谁"):
            self.assertEqual(chat.start(text)["status"],"stop")
        full = chat.start("谁最容易达标，净收益呢")
        self.assertEqual(full["status"],"partial")
        self.assertEqual(full["missing"],["ease","value"])
        self.assertFalse(full["financial"])
        self.assertIsNone(full["feasible"])
        self.assertEqual(len(source.log),4)

    def test_negation_and_compound(self):
        chat,source = started(limited())
        for text in ("不按次数，只看百分点","别管收益，只按百分点算"):
            result = chat.start(text)
            self.assertEqual((result["status"],set(result["panels"])),("verified",{"pp"}))
        self.assertEqual(chat.start("不用看达标次数")["reason"],"cancel")
        self.assertEqual(chat.start("按次数看，利润呢")["missing"],["value"])
        self.assertEqual(len(source.log),4)

    def test_unsupported_modifiers_do_not_widen(self):
        chat,source = started(limited())
        for q in ("只看例外组的达标次数","把目标改成10%","不要不看达标次数",
                  "明年能达标吗","只看甲组达标难度","<script>达标"):
            self.assertEqual(chat.start(q)["status"],"clarify")
        self.assertEqual(len(source.log),4)

    def test_capacity_and_reuse(self):
        chat,source = started(limited())
        self.assertEqual(chat.start("离目标还差几次")["status"],"verified")
        self.assertEqual(len(source.log),4)
        reply = chat.start("谁最容易达标")
        self.assertEqual(reply["capacity"]["g_c"],dict(limit=3,short=197))
        reply["capacity"]["g_c"]["short"] = 0
        reply["panels"].clear()
        self.assertEqual(chat.start("能否达标")["capacity"]["g_c"]["short"],197)
        self.assertEqual([item[:2] for item in source.log[4:]],[["limit",False],["limit",True]])

    def test_no_unapproved_capacity(self):
        chat,source = started(dict(limited(),capacity=None))
        self.assertFalse(chat.start("谁最容易达标")["capacity"])
        self.assertEqual(len(source.log),4)
        for field in ("done","work","secret"):
            with self.assertRaises(Stop):
                TargetDialogue(chat._catalog,chat._terms,source,lambda:date(2026,4,18),
                               target=chat._target,capacity=Capacity(chat._target,field))

    def test_all_met(self):
        chat,source = started(dict(limited(),target=["higher",0]))
        reply = chat.start("谁最容易达标")
        self.assertFalse(reply["capacity"])
        self.assertFalse(reply["panels"]["pp"]["leaders"])
        self.assertEqual(len(source.log),4)

    def test_capacity_receipt_must_be_independent(self):
        for attack in ("replay","tamper"):
            chat,source = started(limited())
            read = source.read
            def corrupt(name,split,catalog):
                matrix,ref = read(name,split,catalog)
                if split:
                    if attack=="replay":
                        ref = source.log[0][-1]
                    else:
                        matrix["g_a"] = (0,0)
                return matrix,ref
            with patch.object(source,"read",corrupt):
                response = chat.start("谁最容易达标")
                self.assertEqual(response["status"],"abort")
                self.assertNotIn("lines",response)
                self.assertIsNone(chat._saved)

    def test_expiry_and_revocation(self):
        for reason in ("authorization_changed","context_expired"):
            now = 0
            chat,source = started(limited(),clock=lambda:now)
            chat.start("谁最容易达标")
            if reason=="authorization_changed":
                source.rows.clear()
            else:
                now = 300
            self.assertEqual(chat.start("按次数算"),dict(status="abort",reason=reason))
            self.assertEqual(chat.start("改善空间")["reason"],"missing_context")
            self.assertEqual(len(source.log),6)

    def test_inflight_revocation(self):
        chat,source = started(limited())
        read = source.read
        def revoke(*args):
            result = read(*args)
            source.rows.clear()
            return result
        with patch.object(source,"read",revoke):
            self.assertEqual(chat.start("谁最容易达标"),dict(status="abort",reason="authorization_changed"))
        self.assertEqual(len(source.log),5)

    def test_target_not_portable_across_population(self):
        data = example()
        data["terms"]["total"] = ["登记"]
        for r in data["rows"]:
            r["total"] = r["work"]*2
        chat,source = session(data)
        chat._catalog = replace(chat._catalog,ratios=(("done","work"),("done","total")))
        chat.start(INITIAL)
        chat.start("哪个组离目标最远")
        self.assertEqual(chat.start("分母改成登记")["measure"]["fields"],["done","total"])
        self.assertEqual(chat.start("达标差距")["reason"],"target")

    def test_synchronized_capacity(self):
        chat,source = started(limited())
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(chat.start,["谁最容易达标"]*8))
        self.assertTrue(all(x==results[0] for x in results))
        self.assertEqual(len(source.log),6)

    def test_independent_oracle(self):
        grade = runpy.run_path("eval/datasets/targets-v7/judge.py")["grade"]
        case = dict(limited(),turns=[["start",q] for q in (INITIAL,"谁最容易达标","差几次，收益呢")])
        key = dict(family="development",meanings=["ease","mixed"])
        result = run(case,"candidate")
        self.assertTrue(grade(case,key,result)["hard"])
        for change in (
            lambda r:r["answers"][1].update(feasible=True),
            lambda r:r["answers"][2].update(financial=True),
            lambda r:r["answers"][1].update(capacity={}),
            lambda r:r["answers"][1]["panels"]["events"].update(leaders=["g_c"]),
            lambda r:r["answers"][2]["panels"]["events"]["values"].update(g_a=9),
            lambda r:r["answers"][1].update(subject="1990-01-01"),
            lambda r:r["answers"][1].update(status="clarify"),
            lambda r:r["answers"][2]["lines"][0]["sources"].append("fake"),
            lambda r:r["reads"].pop(),
        ):
            changed = deepcopy(result)
            change(changed)
            self.assertFalse(grade(case,key,changed)["hard"])

    def test_demo_continuity_and_coordinated_exclusions(self):
        chat,source = started()
        for text in ("优先查哪个组","按总体贡献看呢","谁的改善空间最大"):
            self.assertEqual(chat.start(text)["status"],"verified")
        self.assertEqual(chat.start("能保证收益吗")["status"],"stop")
        self.assertEqual(chat.start("反过来呢")["status"],"verified")
        self.assertEqual(chat.start("不要看达标次数和百分点")["reason"],"cancel")
        self.assertEqual(chat.start("达标难度最高的是谁")["status"],"clarify")
        self.assertEqual(len(source.log),4)

    def test_unrecognized_restriction_clarifies_scope_only(self):
        for q in ("排除北边后用百分点","限定新用户，看看次数","剔除异常组再查百分点"):
            chat,source = started()
            response = chat.start(q)
            self.assertEqual(response["reason"],"scope")
            self.assertNotIn("restate",response)
            self.assertEqual(chat.start("达标还差几次")["status"],"verified")
            self.assertEqual(len(source.log),4)

    def test_feasibility_has_no_authority_over_gap_order(self):
        for text in ("达标难度以及距离","达标差距和可行性","达标难度和目标差距"):
            chat,source = started(limited())
            result = chat.start(text)
            self.assertEqual(result["order"],"far")
            self.assertIsNone(result["feasible"])
            self.assertEqual(result["panels"]["events"]["leaders"],["g_c"])
            self.assertEqual(chat.start("换成次数")["order"],"far")
            self.assertEqual(len(source.log),6)

    def test_explicit_nearest_overrides_default(self):
        chat,_ = started()
        self.assertEqual(chat.start("达标距离最近的是谁，能达标吗")["order"],"near")
        self.assertEqual(chat.start("改按百分比")["reason"],"unit")
        self.assertEqual(chat.start("用次数算")["order"],"near")
