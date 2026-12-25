"""Independent checks for local decisions on synthetic evidence. No planner or network."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import engine
from backend.local_tables.live_evidence import execute
from backend.local_tables.reader import Stop


def evidence(points, *, by="item", issues=None):
    panels = [dict(metric=m, by=by, groups=len(values), value=None,
                   rows=[[k, value, 1, value, None] for k, value in values.items()])
              for m, values in points.items()]
    return dict(currency="USD", rows=len(panels[0]["rows"]), sources=[], links=0,
                issues=issues or {}, panels=panels)


def compare(data, metric="units", **changes):
    plan = dict(task="compare", metric=metric, order="high", drivers=True, decision=True,
                by="item", checks=[])
    return execute(data, "Compare products", {**plan, **changes})


def text(reply, language=0):
    return " ".join(pair[language] for pair in reply["insights"])


class DecisionEvidenceTests(TestCase):
    def test_large_decimal_gap_preserves_footing(self):
        data = evidence({"units": {"Lake": "1000000000000000.00004", "Oak": "1000000000000000.00003"}})
        snapshot = deepcopy(data)
        response = compare(data)
        self.assertIn("0.00001 above Oak", text(response))
        self.assertIn("比 Oak 高 0.00001", text(response, 1))
        self.assertEqual(response["panels"], snapshot["panels"])
        self.assertEqual(data, snapshot)

    def test_relative_lift_uses_second_as_base(self):
        data = evidence({"units": {"Lake": "48", "Oak": "60", "Cove": "33"}})
        answer = compare(data)
        self.assertIn("12 (25.00%) above Lake", text(answer))
        self.assertIn("比 Lake 高 12 (25.00%)", text(answer, 1))
        self.assertIn("Verify estimated profit", text(answer))

    def test_rate_gap_is_points_and_distinguishes_profit(self):
        data = evidence({"margin_pct": {"Lake": "10.5", "Oak": "20.75"},
                         "profit": {"Lake": "50", "Oak": "20"}})
        answer = compare(data, "margin_pct")
        self.assertIn("10.25 percentage points above Lake", text(answer))
        self.assertIn("10.25 个百分点", text(answer, 1))
        self.assertIn("50 USD for Lake", text(answer))
        self.assertIn("优先推算利润率", text(answer, 1))

    def test_profit_comparison_reports_alternative_margin_leader(self):
        data = evidence({"profit": {"Lake": "50", "Oak": "20"},
                         "units": {"Lake": "20", "Oak": "10"},
                         "margin_pct": {"Oak": "40", "Lake": "10"}})
        result = compare(data, "profit", drivers=False)
        self.assertIn("Oak led at 40%", text(result))
        self.assertIn("Lake 为 10%", text(result, 1))

    def test_real_rows_with_loss_leader_do_not_trigger_investment(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sales.csv"
            path.write_text("Date,Product,Quantity,ListPrice,Discount,MaterialCost\n"
                            "2025-01-01,Oak,100,20,0.25,17\n"
                            "2025-01-01,Lake,80,20,0.25,10\n", encoding="utf-8")
            source = engine.analyze(path, [0], lambda *_: None)
        response = compare(source)
        self.assertIn("Oak (100.00)", text(response))
        self.assertIn("Oak, estimated profit is -200.00", text(response))
        self.assertIn("Lake (400.00)", text(response))
        self.assertIn("暂缓扩张", text(response, 1))
        self.assertNotIn("test Oak", text(response))

    def test_no_positive_profit_across_candidates(self):
        data = evidence({"units": {"Lake": "50", "Oak": "30"}, "profit": {"Oak": "0", "Lake": "-5"}})
        result = compare(data)
        self.assertIn("No positive estimated profit", text(result))
        self.assertIn("暂缓扩张", text(result, 1))

    def test_volume_gap_blocks_driver_explanation_and_pilot(self):
        data = evidence({"units": {"Lake": "50", "Oak": "30"}, "profit": {"Oak": "9", "Lake": "5"},
                         "driver_audience": {"Oak": "600", "Lake": "800"}},
                        issues={"volume_gap": 7})
        result = compare(data)
        self.assertNotIn("800", text(result))
        self.assertIn("Reconcile", text(result))
        self.assertIn("先核对", text(result, 1))
        self.assertNotIn("test Lake", text(result))

    def test_tie_is_preserved_and_does_not_pick_a_winner(self):
        data = evidence({"units": {"Oak": "21", "Lake": "21.00"}, "profit": {"Oak": "80", "Lake": "1"}})
        result = compare(data)
        self.assertIn("no unique leader", text(result))
        self.assertIn("并列", text(result, 1))
        self.assertNotIn("test Oak", text(result))

    def test_tied_runner_up_never_drives_an_arbitrary_explanation(self):
        data = evidence({"units": {"Lake": "50", "Oak": "30", "Bay": "30"},
                         "sales": {"Oak": "10", "Lake": "5", "Bay": "2"}})
        result = compare(data, decision=False)
        self.assertIn("above Oak, Bay", text(result))
        self.assertIn("下一名有并列", text(result, 1))
        self.assertNotIn("Comparing sales", text(result))

    def test_alternate_tie_and_loss_base(self):
        data = evidence({"units": {"Lake": "50", "Oak": "30"}, "profit": {"Oak": "10", "Lake": "10"}})
        self.assertIn("tie on estimated profit", text(compare(data)))
        mixed = evidence({"profit": {"Lake": "50", "Oak": "-30"}})
        self.assertIn("80 USD above Oak", text(compare(mixed, "profit")))
        self.assertNotIn("%", text(compare(mixed, "profit")))

    def test_lowest_keeps_low_order_without_expansion_advice(self):
        data = evidence({"units": {"Lake": "20", "Oak": "25"}, "profit": {"Oak": "80", "Lake": "1"}})
        result = compare(data, order="low")
        self.assertIn("5 (20.00%) below Oak", text(result))
        self.assertIn("比 Oak 低", text(result, 1))
        self.assertNotIn("test Lake", text(result))

    def test_mismatched_groups_never_contribute_to_advice(self):
        data = evidence({"units": {"Lake": "20", "Oak": "25"}, "profit": {"Bay": "90", "Lake": "1"}})
        result = compare(data, checks=["profit"])
        self.assertEqual(len(result["panels"]), 1)
        self.assertNotIn("Bay", text(result))
        self.assertIn("withheld", text(result))
        self.assertIn("先补充", text(result, 1))

    def test_contrasts_are_aligned_and_qualified(self):
        data = evidence({"units": {"Lake": "20", "Oak": "25"},
                         "driver_conversion": {"Oak": "0.1", "Lake": "0.2"}})
        result = compare(data)
        self.assertIn("Oak recorded 0.1 and Lake recorded 0.2", text(result))
        self.assertIn("These are associations.", text(result))
        self.assertIn("只能说明关联", text(result, 1))

    def test_trend_change_with_zero_base_and_reversal(self):
        data = evidence({"units": {"2025-01": "0", "2025-02": "40", "2025-04": "10"}}, by="month")
        result = compare(data, task="trend", by="month")
        self.assertIn("rose by 10", text(result))
        self.assertNotIn("%", text(result))
        self.assertIn("1 次上升、1 次下降", text(result, 1))
        self.assertIn("无法确定原因", text(result, 1))

    def test_scope_requires_explicit_check_and_never_relaxes_group_coverage(self):
        data = evidence({"units": {"Lake": "20", "Oak": "25"}})
        plan = dict(task="compare", metric="units", order="high", drivers=False,
                    decision=False, by="item", checks=[])
        with self.assertRaisesRegex(Stop, "live_scope"):
            execute(data, "only in 2025", plan)
        self.assertIn("Oak (25)", text(execute(data, "only in 2025", plan, scope_checked=True)))
        data["panels"][0]["rows"][0][0] = "Oak"
        with self.assertRaisesRegex(Stop, "live_fields"):
            execute(data, "only in 2025", plan, scope_checked=True)

    def test_profit_gap_uses_reconciled_sales_and_cost_differences(self):
        data = evidence({"profit": {"Lake": "50", "Oak": "20"},
                         "sales": {"Lake": "140", "Oak": "160"},
                         "cost": {"Oak": "140", "Lake": "90"}})
        response = compare(data, "profit", decision=False)
        self.assertIn("sales changed by -20 USD and costs by -50 USD", text(response))
        self.assertIn("两项相减", text(response, 1))

    def test_unequal_or_unreconciled_bases_withhold_bridge(self):
        data = evidence({"profit": {"Lake": "50", "Oak": "20"},
                         "sales": {"Lake": "140", "Oak": "160"},
                         "cost": {"Oak": "140", "Lake": "80"}})
        self.assertNotIn("The profit gap equals", text(compare(data, "profit")))
        data["panels"][2]["rows"][1][1:3] = ["90", 2]
        self.assertNotIn("The profit gap equals", text(compare(data, "profit")))

    def test_unequal_observation_counts_require_matched_coverage(self):
        data = evidence({"units": {"Lake": "50", "Oak": "30"}, "profit": {"Oak": "10", "Lake": "5"}})
        data["panels"][0]["rows"][0][2] = 3
        result = compare(data)
        self.assertIn("Record counts vary", text(result))
        self.assertIn("记录数不同", text(result, 1))
        self.assertNotIn("test Lake", text(result))

    def test_delays_and_unit_cost_can_support_different_shipping_modes(self):
        data = evidence({"unit_inbound": {"Road": "4", "Rail": "6"},
                         "delay": {"Rail": "1", "Road": "3"}}, by="mode")
        result = compare(data, "unit_inbound", by="mode", order="low")
        self.assertIn("Road recorded 3 against 1 for Rail", text(result))
        self.assertIn("相同线路和运量", text(result, 1))
        result = compare(data, "unit_inbound", by="mode", order="high")
        self.assertIn("cannot determine investment priority", text(result))

    def test_missing_shipping_evidence_requires_service_verification(self):
        data = evidence({"duration": {"Road": "4", "Rail": "6"}}, by="mode")
        self.assertIn("Verify unit cost", text(compare(data, "duration", by="mode", order="low")))
        data["issues"] = {"unit_cost_gap": 2}
        self.assertIn("暂缓切换", text(compare(data, "duration", by="mode", order="low"), 1))

    def test_one_margin_contrast_per_identical_pair(self):
        data = evidence({"profit": {"Lake": "50", "Oak": "20"},
                         "units": {"Lake": "20", "Oak": "10"},
                         "margin_pct": {"Oak": "40", "Lake": "10"}})
        self.assertEqual(text(compare(data, "profit"), 1).count("对比推算利润率"), 1)
