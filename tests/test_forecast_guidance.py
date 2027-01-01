"""Synthetic, deterministic checks for the local forecasting advice path."""
from copy import deepcopy
from datetime import date, timedelta
from unittest import TestCase

from backend.local_tables.engine import Analysis
from backend.local_tables.forecast_guidance import guidance, is_guidance, is_method_question


def transactions(n=175, flat=False):
    cube = Analysis()
    for i in range(n):
        cube.consume(dict(date=str(date(2025, 1, 1) + timedelta(days=i)),
                          item="Cedar", group="West", units=str(0 if flat else 2+i % 7), price="10"))
    return dict(cube.finish(), currency="USD")


START = "预测未来两年的销售额，用什么算法更准确？"


class ForecastAdvice(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = transactions()

    def test_equivalent_questions_show_an_observed_tie_without_long_term_winner(self):
        before = deepcopy(self.data)
        for q in (START, "销售额未来24个月预测应该用哪种模型?", "预测之后两年收入的话用什么算法更准确呢？",
                  "Which algorithm is most accurate for forecasting sales over the next two years?",
                  "How do I choose the best model to predict revenue for the next 24 months?"):
            with self.subTest(q=q):
                report = guidance(self.data, q)
                self.assertEqual(report["guidance"], "forecast-method-v1")
                self.assertEqual(report["context"]["metric"], "net")
                self.assertEqual(report["context"]["forecast_guidance"]["horizon"], "two")
                self.assertEqual([p["metric"] for p in report["panels"]], ["mae_net", "wape_net"])
                self.assertNotIn("planning", report)
                cn = " ".join(zh for _, zh in report["insights"])
                for part in ("并列", "24 个月", "2025-01", "2025-06", "扣除冲销后的净交易额", "0.00", "84"):
                    self.assertIn(part, cn)
        self.assertEqual(before, self.data)

    def test_followup_preserves_target_and_does_not_invent_trained_models(self):
        start = guidance(self.data, START)
        for q in ("为什么推荐这个方法？", "如何验证？", "回测结果怎么样？", "为什么不用 XGBoost？", "季节性呢？",
                  "What about Prophet?", "How can I validate it?", "Why this method?", "What about seasonality?"):
            with self.subTest(q=q):
                report = guidance(self.data, q, start)
                self.assertEqual(report["context"]["forecast_guidance"]["horizon"], "two")
                if "XGBoost" in q or "Prophet" in q:
                    self.assertIn("没有它的实测误差", report["insights"][0][1])
        for q in ("换成净交易额呢？", "What about net sales?"):
            other = guidance(self.data, q, start)
            self.assertEqual(other["context"]["metric"], "net")
            self.assertEqual(other["panels"][0]["metric"], "mae_net")
            short = guidance(self.data, "短期呢？", other)
            self.assertEqual(short["context"]["metric"], "net")
            self.assertEqual(short["context"]["forecast_guidance"]["horizon"], "short")
            self.assertEqual(guidance(self.data, "换成销售额呢？", short)["context"]["metric"], "net")
            gross = guidance(self.data, "换成正向销售额呢？", short)
            self.assertEqual(gross["context"]["metric"], "gross")
            self.assertIn("未扣冲销", str(gross["insights"]))
            self.assertEqual([p["metric"] for p in gross["panels"]], ["mae_gross", "wape_gross"])

    def test_no_false_score_when_daily_evidence_missing_or_misaligned(self):
        gross = START.replace("销售额", "正向销售额")
        data = transactions(40)
        self.assertFalse(guidance(data, START)["panels"])
        data = transactions(flat=True)
        self.assertEqual([p["metric"] for p in guidance(data, START)["panels"]], ["mae_net"])
        self.assertEqual([p["metric"] for p in guidance(data, gross)["panels"]], ["mae_gross"])
        data = deepcopy(self.data)
        panel = next(p for p in data["panels"] if p["metric"] == "mae_gross")
        panel["rows"][0][2] -= 1
        self.assertFalse(guidance(data, gross)["panels"])
        next(p for p in data["panels"] if p["metric"] == "mae_net")["rows"][0][2] -= 1
        self.assertFalse(guidance(data, START)["panels"])

    def test_reported_amount_is_not_signed_net(self):
        cube = Analysis()
        cube.consume(dict(date="2025-01-01", amount="100"))
        result = dict(cube.finish(), currency="USD")
        start = guidance(result, START)
        self.assertEqual(start["context"]["metric"], "sales")
        self.assertNotIn("未扣冲销", str(start))
        other = guidance(result, "换成净交易额呢？", start)
        self.assertFalse(other["panels"])
        self.assertIn("数据缺口", str(other["insights"]))

    def test_route_guards_and_safe_changes_of_horizon(self):
        prior = guidance(self.data, START)
        self.assertTrue(is_guidance(prior))
        for q in (None, {}, dict(prior, topic="comparison"), dict(prior, guidance="other")):
            self.assertFalse(is_guidance(q))
        for q in ("只看英国，" + START, "Which algorithm should I use to forecast future sales in the UK?"):
            self.assertTrue(is_method_question(q))
            self.assertIsNone(guidance(self.data, q, prior))
        for q in ("用最好的模型预测未来两年销售额", "Use the best algorithm to forecast sales",
                  "Give me your best sales forecast", "销售额"):
            self.assertFalse(is_method_question(q))
            self.assertIsNone(guidance(self.data, q, prior))
        for q in ("预测销售额用什么方法更可靠？", "Which method should I use to forecast sales?"):
            self.assertTrue(is_guidance(guidance(self.data, q)))
        for q in ("为什么？", "怎么做？", "哪种更准？"):
            self.assertEqual(guidance(self.data, q, prior)["context"]["forecast_guidance"]["horizon"], "two")
        for q, n in (("未来一年呢？", 12), ("预测未来三个月销售额用什么模型比较准？", 3)):
            answer = guidance(self.data, q, prior)
            self.assertIn(f"{n} 个月", answer["insights"][-1][1])

    def test_never_replace_an_execution_request_or_drop_unknown_scope(self):
        prior = guidance(self.data, START)
        for q in ("预测未来三个月和未来两年销售额用什么模型比较好？", "预测销售额和净销售额用哪个方法好？",
                  "用 Prophet 预测未来两年销售额", "预测2026年销售额", "预测之后两年销售额是多少，用什么算法最准？",
                  "预测未来两年的净销售额和毛销售额用什么算法更准确？", "只看英国，" + START,
                  "排除你推荐的商品，" + START, "英国用什么模型预测销售额最好?", START + " 另外看看销量排名",
                  "What is the best model to forecast sales for West?", "Which algorithm to forecast sales for A?",
                  "Predict sales for the next 24 months.",
                  "How to forecast profit? Which method?", "Which forecast method is better for product A?"):
            for source in (None, prior):
                with self.subTest(q=q, follow=bool(source)):
                    self.assertIsNone(guidance(self.data, q, source))
