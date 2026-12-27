"""ST-DECIDE. Seen synthetic development cases, no provider or customer data."""
from copy import deepcopy
from decimal import Decimal
from unittest import TestCase

from backend.local_tables import brief, decision_scope, engine
from backend.local_tables.reader import Stop
from tests import test_ranking_integrity as pricing


QUESTION = "最近生意怎么样，哪些商品拖累了业绩？我该先处理什么？"


def days():
    return [[f"2026-01-{i:02d}", p, *v, 0, 5]
            for i in range(5, 19)
            for p, v in (("A", [10, 20] if i < 12 else [5, 15]),
                         ("B", [10, 20] if i < 12 else [12, 20]))]


class BusinessPulseTests(TestCase):
    def setUp(self):
        self.tables = pricing.RankingIntegrity()
        self.addCleanup(self.tables.doCleanups)

    def prepare(self, rows, **options):
        self.path = self.tables.input(rows, **options)
        self.data = engine.analyze(self.path, [0], lambda *_: None)

    def ask(self, text=QUESTION, prior=None):
        def replay(filters):
            prep = dict(sources=self.data["sources"], excluded=[])
            return decision_scope.recalculate(self.path, [0], prep, filters)
        return brief.investigate_brief(self.data, text, prior and prior["context"], prior_report=prior, rescope=replay)

    def test_why_before_action_and_exact_reconciliation(self):
        for ext in ["csv", "xlsx"]:
            for rows in [days(), days()[::-1]]:
                self.prepare(rows, ext=ext)
                for question in (QUESTION, "哪个商品拖累了销售额？",
                                 "How is business doing? Which products are dragging us down?"):
                    with self.subTest(ext=ext, question=question):
                        a = self.ask(question)
                        self.assertTrue(a["focus"]["local"])
                        self.assertNotIn("planning", a)
                        self.assertIn("2026-01-05 – 2026-01-11 → 2026-01-12 – 2026-01-18", a["focus"]["scope"][0])
                        sales, units, profit = a["panels"]
                        self.assertEqual([p["value"] for p in (sales, units, profit)], ["-595.00", "-21.00", "-490.00"])
                        self.assertEqual(sales["rows"], [["A", "-875.00", 14, "1400.00", "525.00"],
                                                        ["B", "280.00", 14, "1400.00", "1680.00"]])
                        for p in a["panels"]:
                            self.assertEqual(sum(Decimal(row[4]) - Decimal(row[3]) for row in p["rows"]), Decimal(p["value"]))
                        self.assertIn("≈-700.00", pricing.words(a))
                        self.assertIn("-175.00", pricing.words(a, 1))
                        self.assertIn("不能确定因果", pricing.words(a, 1))
                        self.assertIn("-875.00", pricing.slide(a))
                        self.assertIn("2026-01-05", pricing.slide(a))

    def test_scope_change_and_multiple_followups(self):
        self.prepare(days())
        first = self.ask()
        saved = deepcopy(first)
        second = self.ask("如果优先考虑利润呢？", first)
        self.assertEqual(second["panels"][0]["value"], "-490.00")
        why = self.ask("Why?", second)
        self.assertIn("成本变化 -175.00", pricing.words(why, 1))
        self.assertEqual(why["panels"], second["panels"])
        self.assertIn("其余 1 款商品合计变化 +210.00", pricing.words(why, 1))
        self.assertNotIn("Recheck ·", pricing.words(second))
        focused = self.ask("那它的利润呢？", first)
        self.assertEqual(focused["context"]["filters"]["item"], ["include", "A"])
        self.assertEqual(focused["panels"][0]["value"], "-700.00")
        branch = self.ask("排除它", first)
        self.assertEqual(branch["rows"], 14)
        self.assertEqual(branch["panels"][0]["value"], "280.00")
        self.assertIn("No product recorded a decrease", pricing.words(branch))
        self.assertNotIn("-875", pricing.words(branch))
        with self.assertRaisesRegex(Stop, "live_ambiguous"):
            self.ask("Exclude it", branch)
        restored = self.ask("恢复全部数据", branch)
        self.assertEqual(restored["panels"], first["panels"])
        self.assertEqual(first, saved)
        self.assertIn("B (+280.00)", pricing.words(self.ask("Which products drove the increase?", first)))
        self.assertEqual(self.ask("哪个商品销量最高？", first)["panels"][0]["rows"][0][0], "B")

    def test_profit_and_refund_boundaries(self):
        rows = days()
        rows[1][-1] = ""
        self.prepare(rows)
        a = self.ask()
        self.assertIn("Missing costs", pricing.words(a))
        self.assertNotIn("profit", [p["metric"] for p in a["panels"]])
        with self.assertRaisesRegex(Stop, "incomplete_cost"):
            self.ask("如果优先考虑利润呢？", a)
        self.prepare([r+[150] for r in days()], header=pricing.HEADER+["RefundAmount"])
        for q in ("为什么利润下滑，怎么改善？", "哪个商品拖累了净销售额？"):
            with self.assertRaisesRegex(Stop, "refund_basis"):
                self.ask(q)
        self.assertNotIn("profit", [p["metric"] for p in self.ask()["panels"]])

    def test_missing_observations_are_not_zero_or_a_reference(self):
        for missing in (1, 2, 18):
            self.prepare(days()[:missing]+days()[missing+1:])
            a = self.ask()
            self.assertEqual(a["focus"]["pulse"], "gap")
            self.assertNotIn("change", a["panels"][0])
            self.assertIn("缺日不能按零计算", pricing.words(a, 1))
            with self.assertRaisesRegex(Stop, "live_ambiguous"):
                self.ask("排除它", a)

    def test_nonparticipating_prior_items_never_silently_expand_a_comparison(self):
        self.prepare([*days(), ["2025-01-01", "C", 10000, 200, 0, 1]])
        report = self.ask()
        self.assertEqual(report["panels"][0]["groups"], 2)
        self.assertIn("1 款商品在两个时段均无记录", pricing.words(report, 1))
        self.assertFalse(self.ask("排除它", report)["focus"]["can_exclude"])

    def test_ties_and_all_products_beyond_preview(self):
        rows = [r for r in days() if r[1] == "A"]
        self.prepare([*rows, *[[a, "C", *rest] for a, _, *rest in rows]])
        a = self.ask()
        self.assertIn("A, C", pricing.words(a))
        with self.assertRaisesRegex(Stop, "live_ambiguous"):
            self.ask("它的利润呢？", a)
        self.prepare([*rows, *[[date, f"Product-{i}", i+100, 20, 0, 5]
                               for date, *_ in rows for i in range(75)]])
        self.assertEqual(len(next(p for p in self.data["panels"] if p["by"] == "item" and p["metric"] == "sales")["rows"]), 10)
        report = self.ask()
        self.assertEqual(len(report["panels"][0]["rows"]), 76)
        self.assertIn("A (-875.00)", pricing.words(report))

    def test_single_observations_not_full_months_or_fortnight(self):
        self.prepare([[f"2026-{m:02d}-01", "A", m, 10, 0, 5] for m in (3, 1, 2)])
        a = self.ask()
        self.assertEqual(a["focus"]["pulse"], "snapshot")
        self.assertEqual(a["panels"][0]["rows"][0][3:], ["20.00", "30.00"])
        self.assertIn("不能推断整月", pricing.words(a, 1))
        self.assertEqual(self.ask("最近两周生意怎么样？")["focus"]["pulse"], "gap")
        self.prepare([["2025-12-31", "A", 1, 10, 0, 5], ["2026-02-28", "A", 2, 10, 0, 5]])
        self.assertEqual(self.ask()["focus"]["pulse"], "gap")

    def test_explicit_goal_cost_exposure_and_zero_denominator(self):
        rows = days()
        for row in rows:
            if row[1] == "A" and row[0] >= "2026-01-12":
                row[2:6] = [10, 20, 0, 9]
        self.prepare(rows)
        a = self.ask("为什么利润下滑，怎么改善？")
        self.assertIn("成本变化 +280.00", pricing.words(a, 1))
        self.assertIn("履约费用", pricing.words(a, 1))
        for row in rows:
            if row[0] < "2026-01-12":
                row[2] = 0
        self.prepare(rows)
        b = self.ask("哪些商品拉动了增长？")
        self.assertIn("非正销量", pricing.words(b, 1))
        self.assertNotIn("≈", pricing.words(b))

    def test_cross_check_disagrees_with_high_sales_on_amount_and_price_tables(self):
        rows = days()
        for row in rows:
            if row[1] == "A" and row[0] >= "2026-01-12":
                row[2:6] = [10, 22, 0, 10]
        self.prepare(rows)
        r = self.ask("How's business?")
        self.assertIn("A recorded higher sales (+140.00) but lower estimated profit (-210.00)", pricing.words(r))
        self.assertIn("目标冲突", pricing.words(r, 1))
        self.assertIn("优先核对", pricing.words(r, 1))
        self.assertFalse(r["focus"]["subject"])
        self.prepare([[d, p, q*price] for d,p,q,price,*_ in rows], header=["Date","Product","Revenue"])
        report = self.ask()
        self.assertEqual(report["panels"][0]["value"], "420.00")
        self.assertNotIn("Trade-off", pricing.words(report))
        self.assertNotIn("Sales bridge", pricing.words(report))
        with self.assertRaisesRegex(Stop, "live_metric"):
            self.ask("Prioritize profit", report)

    def test_unsupported_or_conflicting_scopes_are_not_dropped(self):
        self.prepare(days())
        first = self.ask()
        for text in ("只看加拿大", "最近3天生意怎么样？", "只看去年", "最近两周业绩怎么样？只看7月",
                     "哪些商品拖累了销售额，哪些商品拉动了增长？", "那利润率呢？", "还有呢？"):
            with self.subTest(text=text), self.assertRaises(Stop):
                self.ask(text, first)

    def test_pairing_preserves_precise_daily_inputs(self):
        rows = days()
        for row in rows[:14:2]:
            row[2:5] = ["10.3", "20.01234567890123456", "0.12345678901234567"]
        for ext in ("csv", "xlsx"):
            self.prepare(rows, ext=ext)
            report = self.ask()
            value = Decimal(report["panels"][0]["value"])
            self.assertEqual(value.quantize(Decimal("0.01")), Decimal("-459.76"))
            for query in ("偶发还是持续？", "是偶发还是持续？"):
                self.assertIn("7 组下降", self.ask(query, report)["insights"][0][1])
            # Altering even one day must still invalidate the result.
            self.data["recent"]["weekdays"]["sales"]["A"][0] = "0"
            with self.assertRaisesRegex(Stop, "changed"):
                self.ask()

    def test_paired_day_counterexample_and_followup(self):
        for ext in ("csv","xlsx"):
            self.prepare(days(),ext=ext)
            report=self.ask()
            self.assertTrue(report["focus"]["paired"])
            self.assertIn("7 组下降",self.ask("是偶发还是持续的？",report)["insights"][0][1])
            self.assertIn("-750.00", self.ask("Was it just one day?",report)["insights"][0][0])
            rows=days()
            for r in rows:
                if r[1]=="A" and r[0]>="2026-01-12":
                    r[2:4]=[0 if r[0]=="2026-01-14" else 11,20]
            self.prepare(rows,ext=ext)
            drop=self.ask()
            question=self.ask("是不是某一天造成的？",drop)
            self.assertIn("2026-01-14",question["insights"][0][0])
            self.assertIn("+120.00",question["insights"][0][1])
            self.assertIn("延迟入账",question["insights"][1][1])
            self.assertEqual(drop["panels"][0]["value"],"200.00")
            self.assertEqual(drop["panels"][0]["rows"][0][1],"-80.00")
            self.assertEqual(self.ask("优先看利润",question)["focus"]["metric"],"profit")
