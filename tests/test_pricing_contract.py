"""Public, synthetic regressions for pricing grains and metric completeness."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import engine, quality
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook


PRICE = ["Date", "Product", "Quantity", "ListPrice", "Discount"]
A = ["2025-01-01", "A", 10, 20, 0]
B = ["2025-01-01", "B", 5, 20, 0]
DRIVER = ["Date", "Product", "Quantity", "Users", "ConversionRate", "Frequency", "UnitsPerOrder"]


def panel(result, metric, by="item"):
    return next(p for p in result["panels"] if p["metric"] == metric and p["by"] == by)


class PricingContractTests(TestCase):
    def load(self, columns, rows, kind="csv", drivers=None):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ("synthetic." + kind)
            data = [PRICE + columns, *rows]
            if kind == "csv":
                with path.open("w", newline="", encoding="utf-8") as stream:
                    csv.writer(stream).writerows(data)
            else:
                sheets = [data] + ([[DRIVER, *drivers]] if drivers else [])
                workbook(path, sheets)
            selected = [0, 1] if drivers else [0]
            self.profile = quality.scan(path, selected, lambda *_: None)
            return engine.analyze(path, selected, lambda *_: None,
                                  row_filter=lambda rs, i: quality.filtered(rs, i, []))

    def test_cost_units_reconcile_to_all_views(self):
        for kind in ("csv", "xlsx"):
            for cols, values, cost, profit in (
                (["MaterialCost"], [12], "120.00", "80.00"),
                (["UnitCost"], [12], "120.00", "80.00"),
                (["TotalCost"], [120], "120.00", "80.00"),
                (["MaterialCost", "OrderFee"], [12, 10], "130.00", "70.00"),
            ):
                with self.subTest(kind=kind, cols=cols):
                    result = self.load(cols, [A + values], kind)
                    for dim in ("month", "year", "item"):
                        self.assertEqual(panel(result, "cost", dim)["value"], cost)
                        self.assertEqual(panel(result, "profit", dim)["value"], profit)
                    self.assertEqual(next(p for p in result["series"] if p["metric"] == "profit")["value"], profit)
                    self.assertEqual(engine.display(result["cells"][0][2]["profit"]), profit)
                    if "OrderFee" in cols:
                        self.assertEqual(panel(result, "expense_2")["value"], "10.00")
                        self.assertEqual(panel(result, "unit_cost")["value"], "13.00")
                        self.assertEqual(panel(result, "margin_pct")["value"], "35.00")

    def test_overlapping_or_unknown_costs_never_silently_compound(self):
        for names in (["MaterialCost", "TotalCost"], ["UnitCost", "MaterialCost"],
                      ["TotalCost", "OrderFee"], ["MaterialCost", "Material Cost"],
                      ["HandlingFee"], ["Cost"], ["CostPerBox"]):
            with self.subTest(cols=names), self.assertRaisesRegex(Stop, "^cost_basis$"):
                self.load(names, [A + [12] * len(names)])

    def test_cost_aliases_cannot_override_currency_or_hide_an_unknown_basis(self):
        for field in ("UnitCost", "MaterialCostPerUnit", "RefundAmount", "整单费用", "单件材料成本"):
            with self.subTest(field=field), self.assertRaisesRegex(Stop, "^currency$"):
                engine.schema(["ListPrice (USD)", field + " (EUR)"])
        self.assertEqual(engine.schema(["ListPrice", "Feedback", "Coffee notes"])[0], {"list": 0})
        with self.assertRaisesRegex(Stop, "^cost_basis$"):
            engine.schema(["ListPrice", "MaterialCost (%)"])

    def test_order_fee_cannot_be_repeated_or_implicitly_allocated(self):
        cols = ["MaterialCost", "OrderFee", "OrderID"]
        for rows in ([A + [12, 10, "X"], B + [10, 10, "X"]], [A + [12, 10, ""]]):
            with self.assertRaisesRegex(Stop, "^order_grain$"):
                self.load(cols, rows)

    def test_refund_preserves_old_measure_and_flags_unresolved_basis(self):
        for kind in ("csv", "xlsx"):
            result = self.load(["MaterialCost", "RefundAmount"], [A + [12, 100], B + [10, 0]], kind)
            self.assertEqual(panel(result, "profit")["rows"][0][1], "80.00")
            self.assertIn("refund_basis", result["issues"])
            self.assertFalse(any(p["metric"] == "contribution" for p in result["panels"]))

    def test_daily_records_accumulate_and_compare_exact_keys(self):
        rows = [A + [12], ["2025-01-08", "A", 11, 20, 0, 12]]
        drivers = [r[:3] + [r[2], 1, 1, 1] for r in rows]
        result = self.load(["MaterialCost"], rows, "xlsx", drivers)
        self.assertEqual(result["links"], 2)
        self.assertEqual(panel(result, "units", "month")["value"], "21.00")
        self.assertEqual(panel(result, "profit", "month")["value"], "168.00")
        self.assertEqual(panel(result, "profit")["rows"][0][2], 2)
        self.assertTrue(result["item_dates_aligned"])
        drivers[1][0] = "2025-01-09"
        with self.assertRaisesRegex(Stop, "^mismatch$"):
            self.load(["MaterialCost"], rows, "xlsx", drivers)

    def test_annual_bridge_accumulates_same_month_daily_rows(self):
        rows = [[f"{year}-{month:02}-{day:02}", "A", q, 20, 0, 12]
                for year, q in ((2024, 1), (2025, 2))
                for month in range(1, 13) for day in (1, 8)]
        result = self.load(["MaterialCost"], rows)
        self.assertEqual(panel(result, "profit_delta", "bridge")["value"], "192.00")

    def test_duplicate_day_or_record_id_still_stops(self):
        with self.assertRaisesRegex(Stop, "^duplicate$"):
            self.load(["MaterialCost"], [A + [12], A + [15]])
        for rows in ([A + [12, "R"], B + [10, "R"]], [A + [12, ""]]):
            with self.assertRaisesRegex(Stop, "^record_grain$"):
                self.load(["MaterialCost", "RecordID"], rows)

    def test_equal_counts_are_not_equal_coverage(self):
        for day in ("2025-01-02", "2025-02-01"):
            result = self.load(["MaterialCost"], [A + [12], [day] + B[1:] + [10]])
            self.assertFalse(result["item_dates_aligned"])

    def test_incomplete_cost_keeps_volume_and_withholds_partial_profit(self):
        for kind in ("csv", "xlsx"):
            c = ["2025-01-01", "C", 20, 20, 0, ""]
            c2 = ["2025-01-08", "C", 5, 20, 0, 10]
            for rows in ([A + [12], c, c2], [c, c2, A + [12]], [c2, A + [12], c]):
                with self.subTest(kind=kind, rows=rows):
                    result = self.load(["MaterialCost"], rows, kind)
                    self.assertEqual(self.profile["incomplete"], 0)
                    self.assertEqual(self.profile["missingRows"], 1)
                    self.assertEqual(result["issues"]["incomplete_cost"], 1)
                    self.assertEqual(panel(result, "units")["rows"][0][:2], ["C", "25.00"])
                    self.assertEqual(panel(result, "profit")["rows"], [["A", "80.00", 1, "80.00", None]])
                    self.assertIsNone(panel(result, "profit")["value"])
                    self.assertFalse(any(p["metric"] == "profit" and p["by"] != "item"
                                         for p in result["panels"]))
                    self.assertFalse(any(p["metric"] == "profit" and p["label"] == "C"
                                         for p in result["series"]))
                    self.assertFalse(any("profit" in row[2] for row in result["cells"]))

    def test_zero_units_do_not_erase_line_cost_or_make_a_unit_rate(self):
        result = self.load(["TotalCost"], [["2025-01-01", "A", 0, 20, 0, 10]])
        self.assertEqual(panel(result, "profit")["value"], "-10.00")
        self.assertIsNone(panel(result, "unit_cost")["value"])

    def test_unmapped_charges_do_not_disappear_or_become_unit_costs(self):
        from tests.test_ranking_integrity import compare, slide, words

        for fmt in ("csv", "xlsx"):
            for name in ("OrderCharge", "OrderCharges", "OrderFeeInclTax", "订单费", "平台佣金",
                         "交易佣金", "物流费", "Shipping", "Freight", "Commission (USD)"):
                with self.subTest(fmt=fmt, field=name):
                    r = self.load(["MaterialCost", name], [A + [12, 100], B + [10, 0]], fmt)
                    self.assertEqual(r["issues"]["charge_basis"], 2)
                    self.assertFalse(any(p["metric"] in {"cost", "profit", "margin_pct", "unit_cost"}
                                         for p in r["panels"] + r["series"]))
                    self.assertEqual(panel(r, "units")["value"], "15.00")
                    with self.assertRaisesRegex(Stop, "^charge_basis$"):
                        compare(r, metric="profit")
                    report = compare(r)
                    self.assertNotIn("试点", words(report, 1))
                    self.assertIn("费用", words(report, 1))
                    self.assertIn("withheld", slide(report))
            with self.assertRaisesRegex(Stop, "^currency$"):
                self.load(["MaterialCost (USD)", "Commission (EUR)"], [A + [12, 100]], fmt)
            with self.assertRaisesRegex(Stop, "^cost_basis$"):
                self.load(["TotalCost", "平台佣金"], [A + [120, 100]], fmt)
            clean = self.load(["MaterialCost", "Shipping Method", "Feedback"],
                              [A + [12, "truck", "great"]], fmt)
            self.assertEqual(panel(clean, "profit")["value"], "80.00")

    def test_order_number_aliases_and_confusable_keys(self):
        from tests.test_ranking_integrity import RankingIntegrity, HEADER

        case = RankingIntegrity()
        self.addCleanup(case.doCleanups)
        for fmt in ("csv", "xlsx"):
            for field in ("Order #", "OrderCode", "OrderRef", "订单代码", "订单流水号", "订单序号"):
                for second in ("X", "Ｘ"):
                    with self.subTest(fmt=fmt, field=field, second=second):
                        rows = [A + [12, 10, "X"], B + [10, 10, second]]
                        with self.assertRaisesRegex(Stop, "^order_grain$"):
                            self.load(["MaterialCost", "OrderFee", field], rows, fmt)
                        data = case.prepared(rows, header=HEADER + ["OrderFee", field], ext=fmt)
                        case.assert_fee_hold(data, "order_grain")

    def test_order_fee_is_not_the_entire_cost_and_returns_are_not_ignored(self):
        from tests.test_ranking_integrity import compare, words

        for fmt in ("csv", "xlsx"):
            fees = self.load(["OrderFee"], [A + [10], B + [10]], fmt)
            self.assertEqual(fees["issues"]["incomplete_cost"], 2)
            self.assertEqual(panel(fees, "units")["value"], "15.00")
            self.assertFalse(any(p["metric"] == "profit" for p in fees["panels"]))
            self.assertNotIn("试点", words(compare(fees), 1))
            for field in ("退货金额", "退单金额", "Returns", "SalesReturns", "Sales Return Amount"):
                with self.subTest(fmt=fmt, field=field):
                    r = self.load(["MaterialCost", field], [A + [12, 150], B + [10, 0]], fmt)
                    self.assertEqual(r["issues"]["refund_basis"], 2)
                    self.assertEqual(panel(r, "profit")["value"], "130.00")
                    self.assertNotIn("试点", words(compare(r), 1))


class PricingDateTypeTests(TestCase):
    """Date formatting is cell metadata, not a numeric range or date-like label."""

    def example(self, target="F2", *, style=14, column="TotalCost", invalid=False, second=False,
                kind="n", value="46027", cached=False):
        import re
        from zipfile import ZipFile

        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "input.xlsx"
        sale = ['2026-01-05', 'A', 10, 20, 0]
        sheet = [PRICE + [column], [*sale, 120]]
        if invalid:
            sheet[1][2] = ""
        workbook(path, [sheet, sheet] if second else [sheet])
        with ZipFile(path) as z:
            entries = {n: z.read(n).decode() for n in z.namelist()}
        key = "xl/worksheets/t2.xml" if second else "xl/worksheets/t1.xml"
        if target == "AA2":
            # The fixture writer generates single-letter references. Keep the
            # header and its value aligned across an actual sparse worksheet.
            entries[key] = entries[key].replace('r="F1"', 'r="AA1"').replace('r="F2"', 'r="AA2"')
        formula = "<f>1</f>" if cached else ""
        cell = f'<c r="{target}" s="1" t="{kind}">{formula}<v>{value}</v></c>'
        entries[key], count = re.subn(f'<c r="{target}" .*?</c>', cell, entries[key])
        self.assertEqual(count, 1)
        relpath = "xl/_rels/workbook.xml.rels"
        entries[relpath] = entries[relpath].replace(
            "</Relationships>", '<Relationship Id="style" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
            'Target="styles.xml"/></Relationships>')
        entries["[Content_Types].xml"] = entries["[Content_Types].xml"].replace(
            "</Types>", '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        custom = '<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>' if style == 164 else ""
        entries["xl/styles.xml"] = (
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'{custom}<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="{style}" '
            'applyNumberFormat="1"/></cellXfs></styleSheet>')
        with ZipFile(path, "w") as z:
            for n, payload in entries.items():
                z.writestr(n, payload)
        return path

    def test_reject_dates_in_measure_columns_with_original_coordinates(self):
        for cell, opts in [("F2", {}), ("F2", {"style": 164}), ("C2", {}), ("D2", {}),
                           ("E2", {"style": 20, "value": "0.5"}), ("F2", {"column": "MaterialCost"}),
                           ("F2", {"column": "RefundAmount"}), ("F2", {"column": "OrderFee"}),
                           ("F2", {"cached": True}), ("AA2", {"second": True}),
                           ("F2", {"kind": "d", "value": "2026-01-05", "style": 0})]:
            path = self.example(cell, **opts)
            index = int(opts.get("second", False))
            for analyze in (quality.scan, engine.analyze):
                with self.subTest(cell=cell, opts=opts, path=analyze.__name__):
                    with self.assertRaises(engine.DateMeasure) as caught:
                        analyze(path, [index], lambda *_: None)
                    exc = caught.exception
                    self.assertEqual((str(exc), exc.sheet, exc.cell), ("date_measure", index + 1, cell))

    def test_exclusion_cannot_hide_date_typed_cost(self):
        path = self.example(invalid=True)
        with self.assertRaisesRegex(engine.DateMeasure, "^date_measure$"):
            engine.analyze(path, [0], lambda *_: None,
                           row_filter=lambda rows, i: quality.filtered(rows, i, ["incomplete"]))

    def test_worker_fails_without_report_or_source_echo(self):
        from hashlib import sha256
        import json
        import subprocess
        import sys
        from backend.local_tables import worker

        for prepare in (True, False):
            path = self.example(style=164)
            folder = path.parent
            worker.write(folder / "meta", dict(format="xlsx", prepare=prepare,
                                               digest=sha256(path.read_bytes()).hexdigest()))
            worker.write(folder / "selection", [0])
            subprocess.run([sys.executable, "-B", "-m", "backend.local_tables.worker", str(folder)],
                           check=True, timeout=20)
            self.assertEqual(json.loads((folder / "progress").read_text()),
                             dict(stage="failed", reason="date_measure", cell="F2", sheet=1))
            self.assertFalse((folder / "report").exists())

    def test_date_column_and_ordinary_numbers_stay_valid(self):
        for cell, opts, profit in [("A2", {}, "80.00"), ("A2", {"kind": "d", "style": 0,
                                                                  "value": "2026-01-05"}, "80.00"),
                                   ("F2", {"style": 0}, "-45827.00"),
                                   ("F2", {"style": 2, "value": "0"}, "200.00")]:
            path = self.example(cell, **opts)
            with self.subTest(cell=cell, opts=opts):
                quality.scan(path, [0], lambda *_: None)
                result = engine.analyze(path, [0], lambda *_: None,
                                        row_filter=lambda rows, i: quality.filtered(rows, i, []))
                self.assertEqual(panel(result, "profit")["value"], profit)
        date_only = engine.analyze(self.example(column="RefundDate"), [0], lambda *_: None)
        self.assertEqual(panel(date_only, "units")["value"], "10.00")
        with self.assertRaisesRegex(Stop, "^number$"):
            engine.analyze(self.example(style=0, kind="b", value="0"), [0], lambda *_: None)
        missing = engine.analyze(self.example(value=""), [0], lambda *_: None)
        self.assertEqual(missing["issues"]["incomplete_cost"], 1)
        self.assertFalse(any(p["metric"] == "profit" for p in missing["panels"]))
        csv_result = PricingContractTests().load(["TotalCost"], [A + [46027]], "csv")
        self.assertEqual(panel(csv_result, "profit")["value"], "-45827.00")
