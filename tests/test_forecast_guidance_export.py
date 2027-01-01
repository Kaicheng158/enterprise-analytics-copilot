"""Local method advice stays advisory when exported alongside numeric forecasts."""
from copy import deepcopy
from datetime import date, timedelta
from io import BytesIO
from unittest import TestCase
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from backend.local_tables.engine import Analysis
from backend.local_tables.forecast_guidance import guidance
from backend.local_tables.model_access import public_report
from backend.local_tables.slides import A, export, snapshots


def example(panels):
    return dict(
        topic="forecast", guidance="forecast-method-v1", rows=171, currency="AUD",
        context={"metric": "gross", "forecast_guidance": {"horizon": 24}},
        insights=[["Start with last week & compare.", "先和上周同日比较。"],
                  ["Short tests cannot establish accuracy two years ahead.", "不能据此确定两年后的预测精度。"]],
        panels=panels,
    )


def texts(entries):
    deck = export(entries, "dev-fixture")
    with ZipFile(BytesIO(deck)) as archive:
        return [
            [node.text for node in ET.fromstring(archive.read(name)).iter(f"{{{A}}}t") if node.text]
            for name in archive.namelist() if name.startswith("ppt/slides/slide")
        ]


class GuidanceExport(TestCase):
    def test_saved_analysis_preserves_the_real_guidance_with_or_without_backtests(self):
        question = "未来两年的销售额预测应该选哪种算法？"
        for days, panels in ((25, 0), (155, 2)):
            with self.subTest(days=days):
                analysis = Analysis()
                for i in range(days):
                    day = (date(2025, 1, 1) + timedelta(days=i)).isoformat()
                    analysis.consume(dict(date=day, units=str(2 + i % 7), price="13", item="A"))
                report = guidance(dict(analysis.finish(), currency="AUD"), question)
                self.assertEqual(len(report["panels"]), panels)
                [advice] = texts(snapshots({"a": dict(text=question, report=report, previous=None)}))
                for _, zh in public_report(report)["insights"]:
                    self.assertIn(zh, advice)
                self.assertIn("24", " ".join(advice))

    def test_advice_without_panels_preserves_other_questions_and_original_turns(self):
        report = example([])
        turns = {"a": dict(text="未来两年选什么方法？", report=report, previous=None),
                 "b": dict(text="销量预测", previous=None, report=dict(
                     topic="forecast", rows=171, currency="AUD", context={},
                     panels=[dict(metric="estimate_gross", by="method", groups=1,
                                  rows=[["last", "1280.00", 28]])]))}
        before = deepcopy(turns)
        advice, ordinary = texts(snapshots(turns))
        self.assertEqual(turns, before)
        self.assertEqual(public_report(report)["guidance"], "forecast-method-v1")
        for _, zh in public_report(report)["insights"]:
            self.assertIn(zh, advice)
        self.assertNotIn("DeepSeek", " ".join(advice))
        self.assertNotIn("MAE", " ".join(advice))
        self.assertIn("1280.00", ordinary)
        self.assertIn("STUDIO     /     FORECAST ", " ".join(ordinary))

    def test_error_table_matches_methods_by_name_and_does_not_rank_future_values(self):
        report = example([
            dict(metric="mae_gross", by="method", groups=2,
                 rows=[["mean7", "12.00", 72], ["last", "8.00", 72]]),
            dict(metric="wape_gross", by="method", groups=2,
                 rows=[["last", "9.80", 72], ["mean7", "14.70", 72]]),
            dict(metric="projection_last_gross", by="future", groups=1,
                 rows=[["2030", "999999.00", 1]]),
        ])
        for include_relative in (True, False):
            with self.subTest(relative=include_relative):
                if not include_relative:
                    report["panels"].pop(1)
                [advice] = texts([dict(text="Which model for two years?", report=report)])
                for en, _ in report["insights"]:
                    self.assertIn(en, advice)
                self.assertNotIn("999999.00", advice)
                self.assertLess(advice.index("8.00"), advice.index("12.00"))
                self.assertIn("Historical", " ".join(advice))
                self.assertIn("AUD", " ".join(advice))
                if include_relative:
                    self.assertEqual(advice[advice.index("8.00") + 1], "9.80%")
                    self.assertEqual(advice[advice.index("12.00") + 1], "14.70%")
                else:
                    self.assertNotIn("WAPE", " ".join(advice))
