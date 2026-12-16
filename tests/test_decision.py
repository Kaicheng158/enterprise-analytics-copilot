"""Development fixtures only. No sealed evaluation inputs or answer keys."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction
from unittest import TestCase
from unittest.mock import patch

from backend.discovery.core import Stop
from scripts.decision_runner import session
from scripts.demo_decision import example


QUERY = "上月环比接单中修复比例"


def rising():
    data = example()
    for row in data["rows"]:
        row["done"] = row["work"]-row["done"]
    return data


class DecisionTests(TestCase):
    def setUp(self):
        self.chat,self.source = session(example())
        self.assertEqual(self.chat.start(QUERY)["status"],"verified")

    def test_open_preserves_three_axes_and_evidence(self):
        reply = self.chat.start("优先查哪个组")
        self.assertEqual(reply["next_check"],"mix")
        self.assertEqual({k:v["leaders"] for k,v in reply["cards"].items()},
                         dict(within=["g_a"],net=["g_b"],gap=["g_c"]))
        self.assertEqual(sum(map(Fraction,reply["cards"]["net"]["values"].values())),Fraction(-310,61))
        self.assertEqual(len(set(reply["lines"][0]["sources"])),4)
        reply["fields"].clear()
        reply["cells"]["g_a"].clear()
        self.assertEqual(self.chat.start("改善空间")["cells"]["g_a"],[3,10,9,10])
        self.assertEqual(len(self.source.log),4)

    def test_direction_changes_subject_and_scenario(self):
        self.chat.start("反过来呢")
        gap = self.chat.start("改善空间")
        self.assertEqual(gap["cards"]["gap"]["values"]["g_a"],"0")
        self.assertEqual(gap["subject"],"2026-02-01")
        self.assertEqual(self.chat.start("组内变化")["cards"]["within"]["values"]["g_a"],"60")

    def test_cross_check_then_stop(self):
        self.assertEqual(set(self.chat.start("组内变化")["cards"]),{"within"})
        self.assertEqual(self.chat.start("继续追查")["next_check"],"mix")
        self.assertEqual(self.chat.start("继续查")["status"],"stop")
        self.assertEqual(self.chat.start("为什么")["status"],"stop")
        self.assertEqual(len(self.source.log),4)

    def test_no_target_or_finance_probe(self):
        data = dict(rising(),target=None)
        chat,source = session(data)
        chat.start(QUERY)
        for text in ("收益如何","成本最低的是谁","是不是它导致的"):
            self.assertEqual(chat.start(text)["status"],"stop")
        self.assertEqual(chat.start("达标缺口")["reason"],"target")
        self.assertEqual(len(source.log),2)
        self.assertEqual(set(chat.start("先看哪里")["cards"]),{"within","net"})
        self.assertEqual(len(source.log),4)

    def test_no_target_across_scope_or_month(self):
        for change in (dict(scope="x"),dict(months=("2026-02-01",))):
            chat,source = session(rising())
            chat._target = replace(chat._target,**change)
            chat.start(QUERY)
            self.assertEqual(chat.start("改善空间")["reason"],"target")
            self.assertEqual(len(source.log),2)

    def test_target_contract(self):
        for change in (dict(percent=True),dict(percent=101),dict(direction="unknown")):
            with self.assertRaises(Stop):
                replace(self.chat._target,**change)

    def test_exact_lower_is_better(self):
        chat,_ = session(dict(example(),target=["lower",21]))
        chat.start(QUERY)
        result = chat.start("改善空间")
        self.assertEqual(result["cards"]["gap"]["values"],dict(g_a="9/10",g_b="123",g_c="36"))
        self.assertIn("减少",result["lines"][1]["text"])

    def test_refuse_unbound_filter_and_negation(self):
        for text in ("不要查组内变化","按东北地区看改善空间","改成95%达标缺口","去年同期总体贡献"):
            chat,source = session(rising())
            chat.start(QUERY)
            self.assertEqual(chat.start(text)["status"],"clarify")
            self.assertEqual(len(source.log),2)

    def test_split_and_mix_gates(self):
        for flag in ("segments","allow_mix"):
            chat,source = session(rising())
            chat._catalog = replace(chat._catalog,**{flag:False})
            chat.start(QUERY)
            self.assertEqual(chat.start("总体贡献")["reason"],"split_scope")
            self.assertEqual(len(source.log),2)

    def test_disallow_counts_and_relative(self):
        for query in ("上月环比修复总量","上月环比接单中修复比例相对变化了多少%"):
            chat,source = session(rising())
            self.assertEqual(chat.start(query)["status"],"verified")
            before = len(source.log)
            self.assertEqual(chat.start("先看哪里")["reason"],"metric")
            self.assertEqual(len(source.log),before)

    def test_expiry_and_revoke_invalidate_cache(self):
        self.chat._clock = lambda: float("inf")
        self.assertEqual(self.chat.start("总体贡献")["reason"],"context_expired")
        self.assertEqual(self.chat.start("先看哪里")["reason"],"missing_context")
        chat,source = session(example())
        chat.start(QUERY)
        source.rows.clear()
        self.assertEqual(chat.start("改善空间"),dict(status="abort",reason="authorization_changed"))

    def test_receipt_replay_and_split_tamper(self):
        for attack in ("receipt","total"):
            chat,source = session(rising())
            chat.start(QUERY)
            read = source.read

            def corrupt(*args):
                data,ref = read(*args)
                if attack=="receipt":
                    ref = source.log[0][-1]
                else:
                    data["g_a"] = (0,0)
                return data,ref

            with patch.object(source,"read",corrupt):
                self.assertEqual(chat.start("先看哪里")["status"],"abort")
                self.assertIsNone(chat._saved)

    def test_synchronized_followups(self):
        chat,source = session(rising())
        chat.start(QUERY)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(chat.start,["总体贡献","改善空间","组内变化","先看哪里"]*3))
        self.assertTrue(all(r["status"]=="verified" for r in results))
        self.assertEqual(len(source.log),4)

    def test_zero_denominator_distinguishes_metrics(self):
        data = rising()
        data["rows"][0].update(done=0,work=0)
        chat,source = session(data)
        self.assertEqual(chat.start(QUERY)["status"],"verified")
        self.assertEqual(chat.start("组内变化")["reason"],"group_base")
        self.assertEqual(set(chat.start("先看哪里")["cards"]),{"net","gap"})
        self.assertEqual(len(source.log),4)

    def test_priority_and_conditional_scope(self):
        for text in ("哪组该优先看","哪个组应该先查","我该先查谁"):
            self.assertEqual(self.chat.start(text)["goal"],"open")
        self.assertEqual(self.chat.start("可改善空间")["goal"],"gap")
        self.assertEqual(self.chat.start("哪个组变化最大")["goal"],"within")
        self.assertEqual(len(self.source.log),4)

    def test_weight_reversal_reconciles(self):
        data = example()
        values = [(1,10),(150,1000),(300,1000),(35,100),(0,10),(0,10)]
        for row,(v,d) in zip(data["rows"],values):
            row.update(done=v,work=d)
        chat,_ = session(data)
        chat.start(QUERY)
        report = chat.start("先看哪里")
        self.assertEqual(report["next_check"],"mix")
        self.assertIn("权重项",report["lines"][-1]["text"])

    def test_no_positive_gap_or_change(self):
        data = example()
        for row in data["rows"]:
            row["done"] = row["work"]
        chat,_ = session(data)
        chat.start(QUERY)
        report = chat.start("先看哪里")
        self.assertTrue(all(not c["leaders"] for c in report["cards"].values()))
        self.assertEqual(chat.start("改善空间")["next_check"],"met")
