"""Only synthetic development controls. Never inspect the sealed batch here."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import product
import runpy
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.resources import allocate
from backend.discovery.resources.language import Constraint
from scripts.demo_decision import example,session
from scripts.resources_runner import run
from tests.test_targets import started,limited,INITIAL

CAP = "如果只能多修复10单，哪个组能达标"
OPEN = "哪个组最值得投入资源"


def different():
    data = example()
    for row in data["rows"]:
        row["work"] = 10
        row["done"] = 3 if row["period"]==data["periods"][0] else {
            "g_a":6,"g_b":4,"g_c":4}[row["group"]]
    return data


class ResourceTests(TestCase):
    def test_witness_and_no_added_reads(self):
        chat,source = started()
        result = chat.start(CAP)
        self.assertEqual(result["status"],"verified")
        plan = result["scenario"]
        self.assertEqual(plan["need"],dict(g_a=5,g_b=0,g_c=200))
        self.assertEqual(plan["met"],["g_b"])
        self.assertEqual(plan["plans"],[["g_a"]])
        self.assertIn("剩余 5 次","".join(line["text"] for line in result["lines"]))
        self.assertTrue(result["fixed_base"])
        self.assertIsNone(result["feasible"])
        self.assertEqual(len(source.log),4)

    def test_open_then_budget_and_value(self):
        chat,source = started()
        question = chat.start(OPEN)
        self.assertEqual(question["reason"],"objective")
        self.assertEqual(question["scenario"]["need"]["g_a"],5)
        self.assertFalse(question["scenario"]["plans"])
        self.assertNotIn("restate",question)
        assumed = chat.start("十次")
        self.assertEqual(assumed["scenario"]["limit"],10)
        money = chat.start("那净收益呢")
        self.assertEqual(money["reason"],"value")
        self.assertFalse(money["financial"])
        self.assertEqual(money["scenario"],assumed["scenario"])
        self.assertEqual(len(source.log),4)

    def test_shared_is_not_per_group(self):
        chat,source = started(different())
        self.assertEqual(len(source.log),2)
        r = chat.start("共享上限是6次，哪几个组能达标")
        self.assertEqual(r["scenario"]["eligible"],["g_a","g_b","g_c"])
        self.assertEqual(r["scenario"]["plans"],[["g_a","g_b"],["g_a","g_c"]])
        self.assertEqual(chat.start("每组最多6次")["scenario"]["plans"],[["g_a","g_b","g_c"]])
        self.assertEqual(chat.start("改为4次")["scenario"]["scope"],"each")
        self.assertEqual(chat.start("那合计4次")["scenario"]["plans"],[["g_a"],["g_b"],["g_c"]])
        self.assertEqual(len(source.log),4)

    def test_zero_and_blocked_skip_capacity(self):
        chat,source = started(limited())
        for limit in (0,1,4):
            result = chat.start(f"合计{limit}次能达标吗")
            self.assertFalse(result["scenario"]["plans"])
            self.assertFalse(result["scenario"]["capacity"])
            self.assertEqual(len(source.log),4)
        answer = chat.start(CAP)
        self.assertEqual(len(source.log),6)
        self.assertFalse(answer["scenario"]["eligible"])
        self.assertEqual(answer["scenario"]["capacity"]["g_a"],3)
        answer["scenario"]["capacity"].clear()
        self.assertEqual(chat.start("合计1000次")["scenario"]["capacity"]["g_a"],3)
        self.assertEqual(len(source.log),6)

    def test_all_met_does_not_use_any_resources(self):
        chat,source = started(dict(limited(),target=["higher",0]))
        reply = chat.start(CAP)["scenario"]
        self.assertEqual(len(reply["met"]),3)
        self.assertFalse(reply["plans"])
        self.assertEqual(len(source.log),4)

    def test_nonconvertible_units(self):
        chat,source = started(limited())
        for q in ("合计10工时，能达标吗","只有100元能达标吗","总共5人，谁能达标"):
            result = chat.start(q)
            self.assertEqual(result["reason"],"conversion")
            self.assertFalse(result["scenario"]["plans"])
            self.assertEqual(result["status"],"partial")
        self.assertEqual(len(source.log),4)

    def test_lower_is_better_and_no_wrong_direction_probe(self):
        chat,source = started(dict(different(),target=["lower",20]))
        self.assertEqual(chat.start(CAP)["reason"],"direction")
        self.assertEqual(len(source.log),2)
        self.assertEqual(chat.start("最多少修复四单，谁能达标")["scenario"]["need"],
                         dict(g_a=4,g_b=2,g_c=2))

    def test_invalid_scope_and_budget_fail_before_read(self):
        chat,source = started(different())
        for q in ("每组合计3次","合计2次或4次","只能多接单10单","合计-1次",
                  "合计10.5次","排除一组，合计20次","共享上限是3","合计10次，分母也增加"):
            self.assertEqual(chat.start(q)["status"],"clarify",q)
            self.assertEqual(len(source.log),2)
        self.assertEqual(chat.start(CAP)["status"],"verified")

    def test_permission_and_missing_target(self):
        chat,source = started(dict(different(),target=None))
        self.assertEqual(chat.start(CAP)["reason"],"target")
        self.assertEqual(len(source.log),2)
        chat,source = started(limited())
        chat.start(CAP)
        source.rows.clear()
        self.assertEqual(chat.start(OPEN),dict(status="abort",reason="authorization_changed"))
        self.assertIsNone(chat._bound)
        self.assertIsNone(chat._saved)
        self.assertIsNone(chat._limits)

    def test_deadline_covers_publication(self):
        now = 0
        chat,source = started(limited(),clock=lambda:now)
        original = source.read
        def late(*args):
            nonlocal now
            matrix,receipt = original(*args)
            if args[1]:
                now = 300
            return matrix,receipt
        with patch.object(source,"read",late):
            self.assertEqual(chat.start(CAP),dict(status="abort",reason="context_expired"))
        self.assertIsNone(chat._bound)

    def test_new_question_clears_bound(self):
        chat,_ = started()
        chat.start(CAP)
        chat.start("反过来呢")
        answer = chat.start(OPEN)
        self.assertEqual(answer["subject"],"2026-02-01")
        self.assertIsNone(answer["scenario"]["limit"])

    def test_aggregate_receipt_reuse_rejected(self):
        chat,source = started(limited())
        original = source.read
        with patch.object(source,"read",lambda *a:(original(*a)[0],source.log[0][2])):
            self.assertEqual(chat.start(CAP),dict(status="abort",reason="receipt"))

    def test_concurrent_queries_are_scoped(self):
        chat,source = started(limited())
        with ThreadPoolExecutor(max_workers=4) as pool:
            answers = list(pool.map(chat.start,[CAP]*10))
        self.assertTrue(all(a==answers[0] for a in answers))
        self.assertEqual(len(source.log),6)

    def test_independent_frontier(self):
        judge = runpy.run_path("eval/datasets/resources-v8/judge.py")
        for values in product((0,1,2,5),repeat=3):
            gaps = dict(zip("abc",values))
            for scope,bound in product(("each","shared"),range(7)):
                candidates,plans = judge["choices"](gaps,bound,scope,{"c":1})
                computed = allocate(gaps,Constraint(scope,bound),{"c":1})
                self.assertEqual((computed["eligible"],computed["plans"]),(candidates,plans))

    def test_review_mutations(self):
        grade = runpy.run_path("eval/datasets/resources-v8/judge.py")["grade"]
        case = dict(different(),capacity=None,turns=[["start",INITIAL],["start","合计6次，哪些组能达标"]])
        key = dict(kind="pool",limit=6,scale=1)
        prediction = run(case,"candidate")
        self.assertTrue(grade(case,key,prediction)["hard"])
        for corrupt in (lambda r:r.update(feasible=True),lambda r:r.update(financial=True),
                        lambda r:r.update(fixed_base=False),lambda r:r["scenario"].update(scope="each"),
                        lambda r:r["scenario"]["plans"].pop(),
                        lambda r:r["scenario"]["plans"][0].append("g_c"),
                        lambda r:r["scenario"]["need"].update(g_a=0),
                        lambda r:r["lines"][0]["sources"].append("fake")):
            changed = deepcopy(prediction)
            corrupt(changed["answers"][1])
            self.assertTrue(grade(case,key,changed)["wrong"])
