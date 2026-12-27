"""Synthetic assertions for R01–06. Exercise local aggregation, plans and PPTX only."""

import csv
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from backend.local_tables import decision, decision_scope, engine, worker
from backend.local_tables.live_evidence import execute, ordered
from backend.local_tables.reader import Stop
from backend.local_tables.slides import export
from scripts.verify_table_brief import workbook

HEADER = ["Date", "Product", "Quantity", "ListPrice", "Discount", "MaterialCost"]
PLAN = dict(task="compare", metric="units", by="item", order="high",
            drivers=True, decision=True, checks=["profit"])
A = ["2025-01-01", "A", 10, 20, 0, 12]
B = ["2025-01-01", "B", 5, 20, 0, 10]


def products(n, tied=False):
    return [["2025-01-01", f"P{i}", 1000 if tied else 1000-i, 10, 0, 12 if i == 0 else 5]
            for i in range(n)]


def compare(data, **changes):
    return execute(data, "Compare products", dict(PLAN, **changes))


def words(report, language=0):
    return " ".join(pair[language] for pair in report["insights"])


def slide(report):
    raw = export([dict(text="Synthetic comparison", report=report)], "synthetic")
    with ZipFile(BytesIO(raw)) as z:
        return z.read("ppt/slides/slide1.xml").decode()


class RankingIntegrity(TestCase):
    def input(self, rows, header=HEADER, ext="csv"):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / ("input." + ext)
        if ext == "xlsx":
            workbook(path, [[header, *rows]])
        else:
            with path.open("w", newline="", encoding="utf-8") as stream:
                csv.writer(stream).writerows([header, *rows])
        return path

    def build(self, rows, **opts):
        return engine.analyze(self.input(rows, **opts), [0], lambda *_: None)

    def prepared(self, rows, *, ext="csv", review=False, header=HEADER):
        path = self.input(rows, ext=ext, header=header)
        folder = path.parent
        worker.write(folder / "meta", dict(format=ext, prepare=True, digest=sha256(path.read_bytes()).hexdigest()))
        worker.write(folder / "selection", [0])
        worker.run(folder)
        state = json.loads((folder / "progress").read_text())
        if review:
            self.assertEqual(state["stage"], "review")
            worker.write(folder / "decision", dict(ticket=state["ticket"], incomplete="exclude"))
            worker.run(folder)
            state = json.loads((folder / "progress").read_text())
        self.assertEqual(state["stage"], "ready")
        return json.loads((folder / "report").read_text())

    def test_old_basis_is_opaque_and_never_migrated_in_place(self):
        from fastapi import HTTPException
        from backend.local_tables.routes import Snapshot
        from tests.test_table_preview import PreviewTests

        fixture = PreviewTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.csv.write_text("Date,Item,Revenue\n2024-01-01,A,5\n")
        fixture.prepare(fixture.csv)
        worker.run(fixture.folder)
        args = fixture.project, fixture.uid
        self.assertEqual(fixture.api["get"](*args)["stage"], "ready")
        path = fixture.folder / "progress"
        for basis in ("amount-v2", "amount-v3", "amount-v4", "amount-v5"):
            with self.subTest(basis=basis):
                worker.write(path, dict(json.loads(path.read_text()), basis=basis))
                snapshot = {f.name: f.read_bytes() for f in fixture.folder.iterdir()}
                state = fixture.api["get"](*args)
                self.assertEqual((state["stage"], state.get("reason")), ("failed", "basis"))
                fixture.denied(409, view="cleaned")
                fixture.denied(409)
                for method, rest in (("history", ()), ("cleaned_xlsx", ()), ("cleaned_archive", ("csv",)),
                                     ("presentation", (Snapshot(keys=["synthetic"]),))):
                    with self.subTest(method=method):
                        with self.assertRaises(HTTPException) as caught:
                            fixture.api[method](*args, *rest)
                        self.assertEqual(caught.exception.status_code, 409)
                self.assertEqual(snapshot, {f.name: f.read_bytes() for f in fixture.folder.iterdir()})

    def test_missing_cost_retains_demand_but_never_ranks_partial_profit(self):
        for ext in ("csv", "xlsx"):
            with self.subTest(ext=ext):
                data = self.prepared([A, B, ["2025-01-01", "C", 20, 20, 0, ""]], ext=ext)
                self.assertEqual(data["rows"], 3)
                report = compare(data)
                self.assertIn("C (20.00)", words(report))
                self.assertIn("成本", words(report, 1))
                self.assertNotIn("试点", words(report, 1))
                self.assertNotIn("profit", {p["metric"] for p in report["panels"]})
                self.assertIn("cost", slide(report))
                with self.assertRaisesRegex(Stop, "^incomplete_cost$"):
                    compare(data, metric="profit")

    def test_specialist_never_ranks_partial_cost_or_profit_panels(self):
        from backend.local_tables.plan import answer

        result = self.build([A, B, ["2025-01-01", "C", 20, 20, 0, ""]])
        for query in ("product", "recommendations", "sales"):
            with self.subTest(query=query):
                report = answer(result, query)
                self.assertIn("Missing costs", slide(report))
                self.assertFalse({"cost", "profit", "margin_pct", "unit_cost"} &
                                 {p["metric"] for p in report["panels"]})
        for query in ("profit", "cost"):
            with self.subTest(query=query), self.assertRaises(Stop):
                answer(result, query)

    def test_specialist_cross_checks_restore_the_sales_leaders_omitted_loss(self):
        from backend.local_tables.plan import answer

        data = self.build(products(100))
        brief = answer(data, "recommendations")
        by_metric = {p["metric"]: {r[0]: r[1] for r in p["rows"]} for p in brief["panels"]}
        self.assertEqual(len(by_metric["profit"]), 100)
        self.assertEqual(by_metric["profit"]["P0"], "-2000.00")
        self.assertEqual(by_metric["units"]["P0"], "1000.00")

    def test_explicit_exclusion_stays_scoped_in_summary_rescope_and_slide(self):
        data = self.prepared([A, B, ["2025-01-01", "C", "", 20, 0, 12]], review=True)
        for sample in (data, decision.prepare(data, "只看2025年", None, lambda _: self.build([A, B]))[0]):
            report = compare(sample)
            self.assertIn("2/3", report["insights"][0][0])
            self.assertIn("排除", report["insights"][0][1])
            self.assertIn("排名", words(report, 1))
            self.assertNotIn("试点", words(report, 1))
            self.assertIn("2/3", slide(report))
            self.assertIn("incomplete", slide(report))

    def test_explicit_profit_request_with_missing_cost_stops_before_budget(self):
        from tests.test_studio_live import StudioLiveTests

        fixture = StudioLiveTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.result = self.build([A, B, ["2025-01-01", "C", 20, 20, 0, ""]])
        before = fixture.service.status()
        with self.assertRaisesRegex(Stop, "^incomplete_cost$"):
            fixture.ask("Which product leads profit?")
        self.assertEqual(fixture.calls, [])
        self.assertEqual(fixture.service.status(), before)

    def test_explicit_filter_changes_both_headline_and_export_scope(self):
        data = self.prepared([A, B, ["2025-01-01", "C", "", 20, 0, 12]], review=True)
        report = decision.reconcile(data, "Compare products", PLAN, None,
                                    {"item": ["exclude", "Z"]}, True, "Compare products")
        self.assertIn("2/3", report["focus"]["scope"][0])
        self.assertIn("Product ≠ Z", words(report))
        self.assertIn("Product ≠ Z", slide(report))

    def test_refund_basis_never_authorises_a_pilot_or_net_profit_claim(self):
        data = self.build([A + [100], B + [0]], header=HEADER + ["RefundAmount"])
        report = compare(data)
        self.assertIn("退款", words(report, 1))
        self.assertNotIn("试点", words(report, 1))
        self.assertIn("refund", slide(report))

    def test_after_refund_and_contribution_are_not_aliases_for_estimated_profit(self):
        from backend.local_tables.plan import answer
        from tests.test_studio_live import StudioLiveTests

        fixture = StudioLiveTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        before = fixture.service.status()
        for refund in (True, False):
            data = self.build([A + [100], B + [0]], header=HEADER + ["RefundAmount"]) if refund else self.build([A, B])
            fixture.result = data
            for q in ("退款后哪个商品利润最高？", "净贡献额排名", "哪个商品的贡献额最高？",
                      "销售净额最高的商品", "退货冲减后的毛利", "净 营收最高的商品",
                      "Which product leads net sales?", "Which product leads net contribution?",
                      "Compare contribution margin", "Which product has the highest profit after refunds?"):
                with self.subTest(refund=refund, q=q):
                    with self.assertRaisesRegex(Stop, "^refund_basis$"):
                        execute(data, q, dict(PLAN, metric="profit"))
                    with self.assertRaisesRegex(Stop, "^refund_basis$"):
                        decision.prepare(data, q, None, None)
                    with self.assertRaisesRegex(Stop, "^refund_basis$"):
                        answer(data, q)
                    with self.assertRaisesRegex(Stop, "^refund_basis$"):
                        fixture.ask(q)
            self.assertIn("A (80.00)", words(compare(data, metric="profit")))
            self.assertTrue(execute(data, "Product contributions to growth", PLAN)["panels"])
        self.assertEqual(fixture.calls, [])
        self.assertEqual(fixture.service.status(), before)

    def test_net_sales_and_return_adjustments_stop_before_planning_and_export(self):
        from backend.local_tables.plan import answer
        from tests.test_studio_live import StudioLiveTests

        for ext in ("csv", "xlsx"):
            with self.subTest(ext=ext):
                fixture = StudioLiveTests()
                fixture.setUp()
                try:
                    data = self.build([A + [150], B + [0]], header=HEADER + ["RefundAmount"], ext=ext)
                    fixture.result = data
                    before = fixture.service.status()
                    # The gross A/B ranking (200/100) reverses after settled refunds (50/100).
                    for q, metric in (("哪个商品净销售额最高？", "sales"),
                                      ("退货扣减后的利润最高的商品是什么？", "profit")):
                        with self.subTest(q=q):
                            fixture.proposal = dict(PLAN, metric=metric, drivers=False, decision=False, checks=[])
                            with self.assertRaisesRegex(Stop, "^refund_basis$"):
                                fixture.ask(q)
                            with self.assertRaisesRegex(Stop, "^refund_basis$"):
                                answer(data, q)
                            with self.assertRaisesRegex(Stop, "^refund_basis$"):
                                execute(data, q, fixture.proposal)
                    self.assertEqual(fixture.calls, [])
                    self.assertEqual(fixture.service.status(), before)
                    fixture.proposal = dict(PLAN, drivers=False, decision=False, checks=[])
                    report = fixture.ask("哪个商品销量最高？")
                    self.assertEqual(len(fixture.calls), 1)
                    self.assertIn("A (10.00)", words(report))
                    self.assertIn("10.00", slide(report))
                finally:
                    fixture.doCleanups()

    def test_net_and_deducted_return_variants_stop_before_request(self):
        from backend.local_tables.plan import answer
        from tests.test_studio_live import StudioLiveTests

        for ext in ("csv", "xlsx"):
            fixture = StudioLiveTests()
            fixture.setUp()
            try:
                fixture.result = self.build([A + [150], B + [0]], header=HEADER + ["RefundAmount"], ext=ext)
                before = fixture.service.status()
                for q in (
                    "哪个商品的净 GMV 最高？", "哪个商品的销货净额最高？", "哪个商品的营业净额最高？",
                    "哪个商品退单后的利润最高？", "扣除冲销金额后的销售额排名", "哪个商品的净成交额最高？",
                    "Which item leads net GMV?", "Which item leads net turnover?",
                    "Which item leads sales net of product returns?",
                    "Compare sales after deducting returns", "Compare sales excluding returns",
                    "Which item leads after accounting for sales returns?",
                    "Rank products by returns-adjusted revenue", "Rank sales less returned items",
                    "按net revenue排名", "Compare net_margin by product",
                ):
                    with self.subTest(ext=ext, question=q):
                        metric = "profit" if "利润" in q else "sales"
                        fixture.proposal = dict(PLAN, metric=metric, drivers=False, decision=False, checks=[])
                        with self.assertRaisesRegex(Stop, "^refund_basis$"):
                            fixture.ask(q)
                        with self.assertRaisesRegex(Stop, "^refund_basis$"):
                            answer(fixture.result, q)
                        with self.assertRaisesRegex(Stop, "^refund_basis$"):
                            execute(fixture.result, q, fixture.proposal)
                self.assertEqual(fixture.calls, [])
                self.assertEqual(fixture.service.status(), before)
            finally:
                fixture.doCleanups()

    def test_volume_product_names_and_plain_return_verb_do_not_imply_net_amounts(self):
        from backend.local_tables.ranking import check_basis

        for ext in ("csv", "xlsx"):
            data = self.build([[A[0], "Return Kit", *A[2:], 150], [B[0], "Net Runner", *B[2:], 0]],
                              header=HEADER + ["RefundAmount"], ext=ext)
            # A named comparison still needs its own scope checks, not a refund clarification.
            named = "Compare sales volume for Return Kit and Net Runner"
            check_basis(data, named)
            with self.assertRaisesRegex(Stop, "^live_scope$"):
                execute(data, named, PLAN)
            for q in ("哪个商品销量最高？", "Compare sales volume by product",
                      "Return the product with the most units sold", "Which product leads by units?"):
                with self.subTest(ext=ext, question=q):
                    report = execute(data, q, dict(PLAN, drivers=False, decision=False, checks=[]))
                    self.assertEqual(report["panels"][0]["rows"][0][:2], ["Return Kit", "10.00"])

    def test_transaction_reversals_stay_available_outside_pricing_estimates(self):
        from backend.local_tables.plan import answer

        data = self.build([["2025-01-01", "A", "01", 1, 10], ["2025-01-01", "A", "02", -1, 2]],
                          header=["Date", "Item", "Invoice", "Qty", "Price"])
        for question, metric, amount in (("退货", "returns", "2.00"), ("净销售额", "net", "8.00")):
            panel = answer(data, question)["panels"][0]
            self.assertEqual((panel["metric"], panel["rows"][0][1]), (metric, amount))

    def test_unmatched_dates_no_advice_even_at_equal_counts(self):
        for date in ("2025-01-08", "2025-02-01"):
            with self.subTest(date=date):
                data = self.build([A, [date] + B[1:]])
                report = compare(data)
                self.assertIn("日期", words(report, 1))
                self.assertNotIn("试点", words(report, 1))
                self.assertNotIn("test A", words(report))
                self.assertIn("dates", slide(report))

    def test_explicit_zero_is_covered_while_a_missing_day_is_not(self):
        day = "2025-01-08"
        base = [A, B, [day, "A", 10, 20, 0, 12]]
        partial = self.build(base)
        complete = self.build([*base, [day, "B", 0, 20, 0, 10]])
        self.assertFalse(partial["item_dates_aligned"])
        self.assertTrue(complete["item_dates_aligned"])
        self.assertIn("missing day", words(compare(partial)))
        self.assertNotIn("missing day", words(compare(complete)))
        self.assertEqual(compare(partial)["panels"][0]["value"], compare(complete)["panels"][0]["value"])

    def test_one_observation_is_not_a_ranking(self):
        report = compare(self.build([A]))
        self.assertIn("A", words(report))
        self.assertIn("10.00", words(report))
        self.assertNotIn("Highest", words(report))
        self.assertIn("无法排名", words(report, 1))
        self.assertNotIn("试点", words(report, 1))

    def test_rank_all_items_before_preview_high_low_and_cross_measure(self):
        for ext in ("csv", "xlsx"):
            for n in (2, 40, 41, 100, 200):
                with self.subTest(n=n, ext=ext):
                    data = self.build(products(n), ext=ext)
                    panel = next(p for p in data["panels"] if p["metric"] == "units" and p["by"] == "item")
                    self.assertEqual(len(panel["rows"]), n if n <= 40 else 10)
                    high, low = compare(data), compare(data, order="low")
                    self.assertIn("P0 (1000.00)", words(high))
                    self.assertIn("estimated profit is -2000.00", words(high))
                    self.assertIn(f"P{n-1} ({1001-n}.00)", words(low))
                    for report in (high, low):
                        self.assertEqual(Decimal(report["panels"][0]["value"]), sum(1000-i for i in range(n)))
                        self.assertEqual(report["panels"][0]["groups"], n)
                        self.assertEqual(len(report["panels"][0]["rows"]), n)

    def test_incomplete_legacy_product_comparison_stops_before_budget_or_transport(self):
        from tests.test_studio_live import StudioLiveTests

        fixture = StudioLiveTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        # The formerly rejected case is independently asserted below. Model a
        # legacy import with no private complement and no authorized replay.
        fixture.result = self.build([row[:3] + [row[2] * 10] for row in products(201)],
                                    header=["Date", "Product", "Quantity", "Sales"])
        fixture.result.pop("item_tail")
        before = fixture.service.status()
        with self.assertRaisesRegex(Stop, "live_groups"):
            fixture.ask()
        self.assertEqual(before, fixture.service.status())
        self.assertEqual(fixture.calls, [])
        with self.assertRaisesRegex(Stop, "live_groups"):
            compare(fixture.result)

    def test_wide_prices_keep_ties_and_bottom_rank_outside_the_preview(self):
        for ext in ("csv", "xlsx"):
            for tied in (True, False):
                with self.subTest(ext=ext, tied=tied):
                    data = self.build(products(201, tied), ext=ext)
                    for order in ("low", "high"):
                        report = compare(data, order=order)
                        p = report["panels"][0]
                        self.assertEqual(p["ranking"], dict(total=201, shown=10, ties=201 if tied else 1, order=order))
                        self.assertEqual(len(p["rows"]), 10)
                        self.assertNotIn("item_tail", json.dumps(report))
                        self.assertEqual(Decimal(p["value"]), 201 * (1000 if tied else 900))
                        if tied:
                            self.assertIn("并列", words(report, 1))
                            self.assertIn("no unique leader", words(report))
                            self.assertIn("201 tied for first", slide(report))
                            self.assertNotIn("试点", words(report, 1))
                        else:
                            self.assertEqual(p["rows"][0][0], "P200" if order == "low" else "P0")
                            self.assertIn("P200" if order == "low" else "P0", slide(report))
                            if order == "high":
                                self.assertIn("estimated profit is -2000.00", words(report))

    def test_large_ties_keep_every_candidate_without_a_single_winner(self):
        for ext in ("csv", "xlsx"):
            for n in (41, 100, 200):
                with self.subTest(n=n, ext=ext):
                    report = compare(self.build(products(n, tied=True), ext=ext))
                    self.assertEqual(len(report["panels"][0]["rows"]), n)
                    self.assertIn("并列", words(report, 1))
                    self.assertIn("no unique leader", words(report))
                    self.assertNotIn("试点", words(report, 1))

    def test_followup_binds_and_reranks_a_product_beyond_the_preview(self):
        path = self.input(products(100))
        data = engine.analyze(path, [0], lambda *_: None)
        rules, changed, _ = decision_scope.bind(data, "exclude P99", None)
        self.assertTrue(changed)
        self.assertEqual(rules, {"item": ["exclude", "P99"]})
        scoped = decision_scope.recalculate(path, [0], dict(sources=data["sources"], excluded=[]), rules)
        report = compare(scoped, order="low")
        self.assertEqual(ordered(report["panels"][0], True)[0][0], "P98")
        self.assertEqual(scoped["rows"], 99)

    def test_refund_request_before_local_or_hybrid_planning_does_not_write_history(self):
        from fastapi import HTTPException
        from backend.local_tables.routes import Question
        from tests.test_table_preview import PreviewTests

        fixture = PreviewTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        with fixture.csv.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows([HEADER + ["RefundAmount"], A + [100], B + [0]])
        fixture.prepare(fixture.csv)
        worker.run(fixture.folder)
        for q in ("退款后哪个商品利润最高？", "哪个商品净销售额最高？", "退货扣减后的利润最高的商品是什么？"):
            with self.subTest(q=q):
                with self.assertRaises(HTTPException) as error:
                    fixture.api["ask"](fixture.project, fixture.uid, Question(text=q))
                self.assertEqual((error.exception.status_code, error.exception.detail), (422, "refund_basis"))
                self.assertFalse((fixture.folder / "turns").exists())

    def test_pricing_fee_aliases_require_confirmation_and_keep_volume(self):
        for ext in ("csv", "xlsx"):
            for field in ("OrderFees", "订单手续费", "Order fees (USD)"):
                with self.subTest(ext=ext, fee=field):
                    data = self.build([A + [100], B + [0]], header=HEADER + [field], ext=ext)
                    self.assert_fee_hold(data, "order_fee_basis")
            for amount, expected in [(100, "-20.00"), (10, "70.00")]:
                with self.subTest(ext=ext, amount=amount):
                    data = self.build([A + [amount, "X"], B + [0, "Y"]],
                                      header=HEADER + ["OrderFee", "OrderNo"], ext=ext)
                    report = compare(data, metric="profit")
                    self.assertEqual({r[0]: r[1] for r in report["panels"][0]["rows"]},
                                     {"A": expected, "B": "50.00"})
                    self.assertIn(expected, slide(report))
                    self.assertEqual(compare(data)["panels"][0]["value"], "15.00")

    def assert_fee_hold(self, data, reason):
        from backend.local_tables.plan import answer

        self.assertIn(reason, data["issues"])
        self.assertFalse(any(p["metric"] in {"profit", "cost", "unit_cost", "margin_pct"}
                             or p["metric"].startswith("expense_")
                             for p in data["panels"] + data.get("series", [])))
        self.assertFalse(any("profit" in r[2] for r in data.get("cells", [])))
        for action in (lambda: answer(data, "哪个商品利润最高？"),
                       lambda: compare(data, metric="profit"),
                       lambda: decision.prepare(data, "哪个商品利润最高？", None, None)):
            with self.assertRaisesRegex(Stop, "^" + reason + "$"):
                action()
        report = compare(data)
        self.assertEqual([r[:2] for r in report["panels"][0]["rows"]], [["A", "10.00"], ["B", "5.00"]])
        self.assertNotRegex(words(report) + words(report, 1) + slide(report), r"pilot|试点|80\.00|110\.00")
        self.assertIn("订单", words(report, 1))
        self.assertIn("order", slide(report).lower())

    def test_unallocated_fees_stay_blocked_in_studio_even_after_filtering(self):
        for ext in ("csv", "xlsx"):
            for key in ("OrderNo", "订单编号", "OrderID", "Order No.", "订单编码"):
                with self.subTest(ext=ext, key=key):
                    path = self.input([A + [10, "X"], B + [10, "X"]],
                                      header=HEADER + ["OrderFee", key], ext=ext)
                    with self.assertRaisesRegex(Stop, "^order_grain$"):
                        engine.analyze(path, [0], lambda *_: None)
                    folder = path.parent
                    worker.write(folder / "meta", dict(format=ext, prepare=True,
                                                       digest=sha256(path.read_bytes()).hexdigest()))
                    worker.write(folder / "selection", [0])
                    worker.run(folder)
                    data = json.loads((folder / "report").read_text())
                    self.assert_fee_hold(data, "order_grain")
                    partial = decision_scope.recalculate(
                        path, [0], dict(sources=data["sources"], excluded=[]), {"item": ["include", "A"]})
                    self.assertIn("order_grain", partial["issues"])
                    self.assertFalse(any(p["metric"] == "profit" for p in partial["panels"]))
                    self.assertEqual(compare(partial)["panels"][0]["value"], "10.00")

    def test_mixed_fee_and_id_aliases_do_not_collide_silently(self):
        for cols, error in ((["OrderFees", "OrderFee"], "cost_basis"),
                            (["OrderFee", "OrderNo", "OrderID"], "ambiguous"),
                            (["订单手续费", "TotalCost"], "cost_basis"),
                            (["OrderFees (%)"], "cost_basis"),
                            (["HandlingFees"], "cost_basis"),
                            (["ListPrice", "Order fees (AUD)"], "currency"),
                            (["ListPrice (EUR)", "OrderFees (USD)"], "currency")):
            with self.subTest(cols=cols), self.assertRaisesRegex(Stop, "^" + error + "$"):
                engine.schema(["ListPrice", *cols] if error != "currency" else cols)

    def test_cleaning_cannot_turn_one_piece_of_an_order_into_the_whole_order(self):
        for ext in ("csv", "xlsx"):
            with self.subTest(ext=ext):
                other = B.copy()
                other[2] = ""
                data = self.prepared([A + [10, "X"], other + [10, "X"]], review=True,
                                     header=HEADER + ["OrderFee", "OrderNo"], ext=ext)
                self.assertIn("order_grain", data["issues"])
                self.assertEqual(compare(data)["panels"][0]["value"], "10.00")
                with self.assertRaisesRegex(Stop, "^order_grain$"):
                    compare(data, metric="profit")
