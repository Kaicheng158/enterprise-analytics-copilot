"""Synthetic scoped forecasts through the same signed Studio API used by the UI."""
import csv
from datetime import date, timedelta
from hashlib import sha256
from unittest import TestCase

from backend.local_tables import routes, worker
from backend.local_tables.forecast_guidance import guidance, is_method_question
from tests import test_studio_local_review as api

QUESTION = "未来两年销售额预测，哪个方法更准确？"


class ForecastScope(TestCase):
    def setUp(self):
        self.app = api.StudioLocalReviewTests()
        self.addCleanup(self.app.doCleanups)
        self.app.setUp()
        folder = self.app.folder
        source = folder / "input.csv"
        with source.open("w", newline="", encoding="utf-8") as out:
            writer = csv.writer(out)
            writer.writerow(["Date", "Product", "Quantity", "UnitPrice", "Country"])
            for i in range(371):
                when = (date(2024, 12, 1) + timedelta(days=i)).isoformat()
                writer.writerow([when, "Cedar", 5 + i % 7, 10, "United Kingdom"])
                writer.writerow([when, "Elm", 12 + i % 3, 10, "Germany"])
        meta = routes.load(folder / "meta")
        routes.write(folder / "meta", dict(meta, digest=sha256(source.read_bytes()).hexdigest()))
        worker.run(folder)
        self.assertEqual(routes.load(folder / "progress")["stage"], "ready")
        self.result = routes.load(folder / "report")

    def ask(self, text, prior=None, *, local=False):
        mode = {} if local else self.app.live
        answer = self.app.request(dict(text=text, previous=(prior or {}).get("turn"), **mode))
        self.assertNotIn("planning", answer)
        self.assertNotIn("filters", answer["context"])
        return answer

    def test_scope_changes_replay_only_matching_days_and_allow_explicit_reset(self):
        uk = self.ask("只看英国，" + QUESTION)
        self.assertEqual(uk["rows"], 371)
        self.assertIn("United Kingdom", uk["insights"][1][1])
        self.assertEqual(uk["guide_scope"][0], "Region = United Kingdom")
        errors = {r[0]: r[1] for r in uk["panels"][0]["rows"]}
        self.assertEqual(errors["weekday8"], "0.00")
        net = self.ask("换成净交易额呢？", uk, local=True)
        self.assertEqual(net["context"]["metric"], "net")
        self.assertEqual(net["rows"], 371)
        germany = self.ask("只看德国呢？", net)
        self.assertEqual(germany["rows"], 371)
        self.assertIn("Germany", germany["insights"][1][1])
        self.assertEqual(germany["context"]["metric"], "net")
        german = {r[0]: r[1] for r in germany["panels"][0]["rows"]}
        self.assertNotEqual(german["weekday8"], "0.00")
        explain = self.ask("针对刚才那次回测，我该如何验证才稳妥？", uk)
        self.assertEqual(explain["panels"], uk["panels"])
        self.assertEqual(explain["insights"][1:], uk["insights"][1:])
        self.assertEqual(explain["guide_scope"], uk["guide_scope"])
        self.assertIn("MAE", explain["insights"][0][0])
        self.assertIn("24", explain["insights"][-1][0])
        original = self.ask("怎么验证？", uk)
        self.assertEqual(uk["panels"], original["panels"])
        all_rows = self.ask("清除全部筛选", germany)
        self.assertEqual(all_rows["rows"], 742)
        self.assertNotIn("Germany", str(all_rows["insights"]))
        self.assertFalse(self.app.case.requests)

    def test_no_global_scores_for_unresolved_scope_and_no_leader_from_a_method_table(self):
        prior = self.ask("Which method should I use to predict sales for United Kingdom?")
        saved = self.app.turns.read_bytes()
        for text in ("用什么算法预测2025年销售额更准确？", "排除第一名", "只看未知市场，" + QUESTION, "Which model should I use to forecast sales in IT?",
                     "Which product has the highest sales in Atlantis?", "预测英国和德国未来两年的销售额用哪种模型好？"):
            with self.subTest(text=text):
                error = self.app.request(dict(text=text, previous=prior["turn"], **self.app.live), expected=(422,))
                self.assertIn(error["detail"], ("live_method", "live_context", "live_filter", "live_ambiguous"))
                self.assertEqual(self.app.turns.read_bytes(), saved)
        self.assertFalse(self.app.case.requests)

    def test_scoped_guidance_to_rank_does_not_reopen_other_markets(self):
        prior = self.ask("Which method should I use to predict sales for United Kingdom?")
        for mode in ({}, self.app.live):
            report = self.app.request(dict(text="Which product has the highest sales?",
                                           previous=prior["turn"], **mode))
            self.assertEqual(report["rows"], 371)
            self.assertEqual(report["focus"]["metric"], "net")
            self.assertTrue(report["focus"]["followup"])
            self.assertIn("United Kingdom", report["focus"]["scope"][0])
            self.assertEqual([r[0] for r in report["panels"][0]["rows"]], ["Cedar"])
            self.assertIn("无法排名", str(report["insights"]))
            self.assertNotIn("Elm", str(report))
        self.assertEqual(len(self.app.case.requests), 1)

    def test_chinese_conversation_and_execution_boundary(self):
        for text in ("How should I forecast sales for two years?", "我想知道如果要预测未来两年的销售额使用什么模型比较准确呢？",
                     "预测未来两年的销售额，有什么好的建议？", "针对这份数据，预测未来两年的销售额应该选哪个模型？",
                     "What would you recommend for forecasting sales 2 years ahead?", "你觉得用什么模型预测未来两年销售额比较准？", "预测未来两年的GMV用什么算法更准确呢？",
                     "如何预测未来两年的销售额？", "How can I forecast sales for the next two years?"):
            self.assertTrue(guidance(self.result, text), text)
        prior = self.ask(QUESTION)
        for text in ("那你会推荐哪种？", "为什么不考虑XGBoost?", "哪种比较好？", "你说的 MAE 是什么？", "WAPE是什么意思？"):
            prior = self.ask(text, prior)
        self.assertIn("绝对误差", prior["insights"][0][1])
        self.assertFalse(self.app.case.requests)
        for text in ("请帮我准确预测未来两年的销售额", "用你推荐的模型预测未来两年的销售额",
                     "请用最好的算法帮我预测未来两年的销售额", "Give me an accurate sales forecast for the next 2 years"):
            self.assertFalse(is_method_question(text))
            self.assertIsNone(guidance(self.result, text))
