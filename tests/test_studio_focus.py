"""Independent focus arithmetic, scope and ambiguity checks for Studio D1."""

from unittest import TestCase

from backend.product_facade.studio_focus import Clarify, facts, resolve


class FocusTests(TestCase):
    s = dict(months=["2023-12", "2024-01", "2024-02"], regions=["West", "Central"],
             totals=["0", "200", "125"], values=[["0", "0"], ["100", "100"], ["25", "100"]],
             version=1)

    def test_period_and_zero(self):
        f = resolve("West 2024-01 sales", self.s)
        self.assertEqual(facts([self.s], f), dict(amount="100", before="0", delta="100", rate=None))
        dec = resolve("上个月呢", self.s, f)
        self.assertEqual((dec["m"], dec["r"]), (0, 0))
        self.assertIsNone(facts([self.s], dec)["before"])
        with self.assertRaises(Clarify):
            resolve("上个月呢", self.s, dec)

    def test_tie_and_rank(self):
        f = resolve("1月各地区排名", self.s)
        self.assertEqual(f["kind"], "rank")
        self.assertEqual(facts([self.s], f)["amount"], "200")
        self.assertEqual(facts([self.s], resolve("Sales trend", self.s))["rate"], "-37.50")

    def test_peer_order(self):
        peer = dict(self.s, version=3, totals=["0", "200", "95"])
        f = resolve("Compare versions", self.s)
        self.assertEqual(facts([peer, self.s], f), dict(amount="95", before="125", delta="-30",
                                                        rate="-24.00", changed=[2]))

    def test_refuse(self):
        for q in ("sales profit", "南区销售", "exclude West sales", "North sales",
                  "2025-01", "订单销售额", "West Central", "13月", "yearly revenue",
                  "销售额大于100", "2024-01 vs 2024-02", "trend <script>"):
            with self.subTest(q=q), self.assertRaises(Clarify):
                resolve(q, self.s)
        with self.assertRaises(Clarify):
            resolve("1月", dict(self.s, months=["2023-01", "2024-01"]))

    def test_guided_prompts(self):
        for q, k in [
            ("查看销售趋势和异常月份", "trend"), ("找出各地区对增长的贡献", "regions"),
            ("对比两版销售额", "versions"), ("自主探索值得关注的变化", "trend"),
            ("Sales trend and unusual months", "trend"), ("Regional contributions to growth", "regions"),
            ("Explore sales changes", "trend"), ("Region ranking", "rank"),
            ("生成热力图", "heat"), ("How is this calculated?", "trend"),
            ("哪个地区拖累了销售", "regions"), ("各地区占比和构成", "regions"),
        ]:
            with self.subTest(q=q):
                self.assertEqual(resolve(q, self.s)["kind"], k)
