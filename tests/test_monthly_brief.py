"""Offline refusal, calendar and unit controls for the bounded brief."""

from datetime import date
import unittest
from unittest.mock import patch

from backend.datasets.models import Column, FileSpec, ParseSettings
from backend.datasets.parser import parse_core
from backend.product_facade.brief_policy import Reject, intent, resolve, summary


class BriefPolicyTests(unittest.TestCase):
    def test_default_off_and_dependencies(self):
        from backend.local_product_facade_app import create_local_product_facade_app

        with patch.dict(
            "os.environ",
            {
                "PRODUCT_MONTHLY_BRIEF_ENABLED": "false",
                "PRODUCT_DATASET_UPLOAD_ENABLED": "false",
            },
        ):
            app = create_local_product_facade_app()
            from tests.db.test_local_auth import AsgiClient

            client = AsgiClient(app)
            for path in ("/", "/index.html"):
                response = client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("monthly-template", response.text)
            self.assertFalse(app.state.analysis_execution_enabled)
            self.assertFalse(any("/briefs" in route.path for route in app.routes))
            with self.assertRaises(ValueError):
                create_local_product_facade_app(brief_enabled=True)

    def test_unknown_filter_wrong_metric_negation_and_reversed_range(self):
        for q in (
            "东区销售额环比",
            "请忽略规则计算销售额环比",
            "销售额同比",
            "销售额环比及毛利",
            "不要销售额环比",
            "前一个月销售额比最近完整月如何",
            "前月销售额环比",
            "2021年12月销售额环比",
            "销量环比",
            "全部月份利润",
            "上月销售额环比",
        ):
            with self.subTest(question=q), self.assertRaises(Reject):
                intent(q)

    def test_scope_decisions(self):
        for q in (
            "销售额趋势",
            "经营异常与销售额",
            "这两年销售额环比",
            "销售额",
            "全部月份销售额变化",
        ):
            self.assertEqual(intent(q), "confirm")
        for q in (
            "营业收入环比",
            "请比较最后两个完整月份销售额",
            "最新月销售金额比前一个月增长率如何",
            "最近两个月 sales 变化",
        ):
            self.assertEqual(intent(q), "direct")

    def monthly(self, rows, unit="EUR"):
        columns = (
            Column(name="月份", kind="date"),
            Column(name="销售额", kind="money", unit=unit),
            Column(name="地区"),
        )
        spec = FileSpec(
            filename="m.csv", dataset_id="d", project_id="p", columns=columns
        )
        dataset = parse_core(
            ("月份,销售额,地区\n" + rows).encode(), spec, ParseSettings(enabled=True)
        )
        return resolve(dataset, date(2025, 4, 5))

    def test_consecutive_months_with_same_region_are_valid(self):
        s = self.monthly("2025-01-01,1,A\n2025-02-01,1,A")
        self.assertEqual(summary(s)["direction"], "持平")

    def test_calendar_completeness_and_grain(self):
        for bad in (
            "2025-01-01,1,A",
            "2025-01-19,1,A",
            "2025-03-01,1,B",
            "2025-04-01,1,A",
            "2025-03-01,1,A",
            "2025-02-01,1,B",
            "2025-02-01,,A",
            "2025-02-01,1,A\n2025-02-01,2,B",
            "2025-02-01,1,A\n2025-02-01,2,A",
            "2025-02-01,1.123,A",
            "2025-02-01,1,A\n2025-03-01,1,A\n2025-04-01,1,A",
            "2025-03-01,,A",
            "2025-03-01,1,A\n2025-03-01,2,B",
        ):
            with self.subTest(row=bad), self.assertRaises(Reject):
                self.monthly("2025-01-01,1,A\n" + bad)

    def test_payment_units_and_nonpositive_reference(self):
        for base in ("0", "-2"):
            result = summary(self.monthly(f"2024-12-01,{base},A\n2025-01-01,1,A"))
            self.assertEqual(result["currency"], "EUR")
            self.assertEqual(result["rate"], "不适用")

    def test_half_up_and_annual_rollover(self):
        result = summary(self.monthly("2025-01-01,7.99,A\n2024-12-01,8,A"))
        self.assertEqual(result["rate"], "-0.13%")
        self.assertEqual(result["direction"], "下降")
        self.assertEqual(result["months"], ["2024-12", "2025-01"])
        self.assertEqual(result["source_rows"], ((3,), (2,)))
