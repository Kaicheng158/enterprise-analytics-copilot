"""Synthetic business-return checks. Provider proposals use a recording transport."""
import json
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import decision, decision_scope, engine, live_studio
from backend.local_tables.live_evidence import catalog
from backend.local_tables.reader import Stop
from tests import test_ranking_integrity as ranking, test_studio_live as studio


QUESTION = "哪款产品收益最好？推荐继续卖哪一款？"
TRANSACTIONS = ["Date", "Product", "Quantity", "UnitPrice"]
DAY = "2026-01-05"
LINES = [[DAY, "Sun", 12, 10], [DAY, "Sun", -4, 10], [DAY, "Moon", 10, 10], [DAY, "Star", 3, 5]]
COMPARE = dict(task="compare", by="item", metric="gross", order="high",
               decision=False, drivers=False, checks=[])
REFINE = dict(COMPARE, task="refine", by="none", metric="none")


class ProductReturnTests(TestCase):
    def setUp(self):
        self.tables = ranking.RankingIntegrity()
        self.addCleanup(self.tables.doCleanups)
        self.mock = studio.StudioLiveTests()
        self.addCleanup(self.mock.doCleanups)
        self.mock.setUp()

    def transactions(self, rows=LINES, ext="csv"):
        self.path = self.tables.input(rows, header=TRANSACTIONS, ext=ext)
        self.data = engine.analyze(self.path, [0], lambda *_: None)
        return self.data

    def ask(self, text, plan=COMPARE, prior=None):
        def rescope(filters):
            prep = dict(sources=self.data["sources"], excluded=[])
            return decision_scope.recalculate(self.path, [0], prep, filters)

        self.mock.proposal = plan
        return self.mock.service.ask(self.data, text, "1" * 64, lambda: None,
                                     rescope=rescope, prior_report=prior)

    def test_transactions_use_reversals_not_the_gross_leader_or_profit(self):
        for ext in ("csv", "xlsx"):
            data = self.transactions(ext=ext)
            for question in (QUESTION, "哪款商品的收益最高？还值得继续销售吗？",
                             "Which product has the best financial return? Which should we keep selling?"):
                for r in (decision.local_report(data, question), self.ask(question)):
                    self.assertEqual(r["focus"]["metric"], "net")
                    self.assertEqual(r["panels"][0]["rows"][0][:2], ["Moon", "100.00"])
                    self.assertTrue(r["context"]["decision"])
                    self.assertTrue({"gross", "returns"} <= {p["metric"] for p in r["panels"]})
                    self.assertIn("冲销", ranking.words(r, 1))
                    self.assertIn("补齐", ranking.words(r, 1))
                    self.assertIn("成本", ranking.words(r, 1))
                    self.assertIn("候选", ranking.words(r, 1))
                    self.assertNotIn("试点", ranking.words(r, 1))
                    self.assertIn("cost", ranking.slide(r))
            self.assertEqual(json.loads(self.mock.calls[0]["messages"][1]["content"]),
                             dict(question=QUESTION, catalog=catalog(data)))

    def test_profit_and_sales_disagree(self):
        self.data = self.tables.build([[DAY, "Sun", 12, 20, 0, 17], [DAY, "Moon", 10, 20, 0, 10]])
        for r in (decision.local_report(self.data, QUESTION),
                  self.ask(QUESTION, dict(COMPARE, metric="units", order="low"))):
            self.assertEqual(r["focus"]["metric"], "profit")
            self.assertEqual(r["focus"]["order"], "high")
            self.assertEqual(r["panels"][0]["rows"][0][:2], ["Moon", "100.00"])
            self.assertIn("Sun", ranking.words(r, 1))
            self.assertIn("240.00", ranking.words(r, 1))
            self.assertIn("推算利润", ranking.words(r, 1))

    def test_sales_only_without_costs(self):
        self.data = self.tables.build([[DAY, "Sun", 200], [DAY, "Moon", 300]],
                                      header=["Date", "Product", "Revenue"])
        r = self.ask(QUESTION, dict(COMPARE, metric="sales"))
        self.assertEqual(r["focus"]["metric"], "sales")
        self.assertIn("Moon", ranking.words(r, 1))
        self.assertIn("成本", ranking.words(r, 1))
        self.assertNotIn("试点", ranking.words(r, 1))

    def test_reuse_only_the_confirmed_scope_and_measure(self):
        self.transactions()
        first = self.ask(QUESTION)
        why = self.ask("为什么？", REFINE, first)
        filtered = self.ask("排除它呢？", dict(REFINE, metric="gross"), why)
        self.assertEqual(filtered["context"]["filters"], {"item": ["exclude", "Moon"]})
        self.assertEqual(filtered["panels"][0]["rows"][0][:2], ["Sun", "80.00"])
        self.assertIn("成本", ranking.words(filtered, 1))
        gross = self.ask("改看正向销售额最高的产品", REFINE, first)
        self.assertEqual(gross["focus"]["metric"], "gross")
        self.assertEqual(gross["panels"][0]["rows"][0][:2], ["Sun", "120.00"])
        self.assertEqual(self.ask("那净销售额呢？", REFINE, gross)["focus"]["metric"], "net")
        with self.assertRaisesRegex(Stop, "^incomplete_cost$"):
            self.ask("改按利润排名", REFINE, first)
        self.assertEqual(len(self.mock.calls), 5)

    def test_switch_between_volume_and_transaction_amounts(self):
        self.transactions()
        first = self.ask(QUESTION)
        volume = self.ask("改按销量排名", REFINE, first)
        self.assertEqual(volume["focus"]["metric"], "units")
        self.assertEqual(volume["panels"][0]["rows"][0][:2], ["Sun", "12.00"])
        self.assertNotIn("financial", volume["context"])
        sales = self.ask("改按销售额呢？", REFINE, volume)
        self.assertEqual(sales["panels"][0]["rows"][0][:2], ["Moon", "100.00"])
        self.assertIn("正向销售额最高为 Sun", ranking.words(sales, 1))
        self.assertNotIn("候选", ranking.words(sales, 1))
        self.assertEqual(self.ask("Which product has the highest return rate?", COMPARE)["focus"]["metric"],
                         "return_pct")

    def test_old_transactions_without_volume_and_large_catalog(self):
        self.transactions(LINES + [[DAY, f"Product-{i}", 1, 1] for i in range(500)], ext="xlsx")
        self.data["panels"] = [p for p in self.data["panels"] if p["metric"] != "units"]
        r = self.ask(QUESTION)
        self.assertEqual(r["panels"][0]["groups"], 503)
        self.assertEqual(r["panels"][0]["rows"][0][:2], ["Moon", "100.00"])
        self.assertIn("成本", ranking.words(r, 1))
        self.assertNotIn("units", {p["metric"] for p in r["panels"]})
        self.assertLess(len(r["panels"][0]["rows"]), 503)
        with self.assertRaisesRegex(Stop, "live_metric"):
            self.ask("改按销量呢？", REFINE, r)

    def test_explicit_profit_missing_no_charge_and_no_fabricated_roi(self):
        self.transactions()
        for q in ("哪个产品利润最高？", "Which product is most profitable?"):
            with self.assertRaisesRegex(Stop, "^incomplete_cost$"):
                self.ask(q)
        self.assertEqual(self.mock.calls, [])
        for q in ("产品投资收益率最高的是哪个？", "Which product has the highest ROI?"):
            with self.assertRaisesRegex(Stop, "live_metric"):
                self.ask(q)
        with patch.object(live_studio, "investigate_brief", side_effect=AssertionError):
            with self.assertRaisesRegex(Stop, "live_fields"):
                self.ask(QUESTION, dict(REFINE, task="fields"))

    def test_no_unverified_choice_with_tied_or_negative_values(self):
        for value in (1, -1):
            self.transactions([[DAY, "Sun", value, 10], [DAY, "Moon", value, 10]])
            r = decision.local_report(self.data, QUESTION)
            self.assertIn("并列", ranking.words(r, 1))
            self.assertNotIn("试点", ranking.words(r, 1))
            with self.assertRaisesRegex(Stop, "live_ambiguous"):
                decision.local_report(self.data, "排除它", r)
        self.transactions([[DAY, "Sun", -1, 10], [DAY, "Moon", -1, 20]])
        self.assertNotIn("候选", ranking.words(decision.local_report(self.data, QUESTION), 1))
