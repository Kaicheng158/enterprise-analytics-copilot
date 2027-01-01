"""Public synthetic product checks. These are development tests, not held-out questions."""

from copy import deepcopy
from decimal import Decimal
from unittest import TestCase

from backend.local_tables import decision
from backend.local_tables.investigation_v8 import investigate
from backend.local_tables.live_evidence import execute
from tests import test_ranking_integrity as fixtures


DAY = "2025-01-01"
THREE = [[DAY, "High", 10, 12, 0, 11], [DAY, "Middle", 8, 12, 0, 8], [DAY, "Thin", 5, 12, 0, 2]]
JOINT = "哪个商品销量最高且利润最高？"


class InvestigationChecks(TestCase):
    def setUp(self):
        self.files = fixtures.RankingIntegrity()
        self.addCleanup(self.files.doCleanups)

    @staticmethod
    def draft(data):
        answer = execute(data, "Compare products", fixtures.PLAN, full_evidence=True)
        answer["focus"] = dict(metric="units", order="high", by="item")
        return answer

    def test_joint_does_not_change_strict_answer_or_parent(self):
        for ext in ("csv", "xlsx"):
            with self.subTest(ext=ext):
                data = self.files.build(THREE, ext=ext)
                saved = deepcopy(data)
                joint = decision.local_report(data, JOINT)
                self.assertIn("No product meets all criteria", joint["insights"][0][0])
                extra = joint["insights"][1]
                self.assertIn("推算利润第 3 名", extra[1])
                self.assertIn("前 2 名（含并列）", extra[1])
                self.assertIn("Middle，销量 8.00、推算利润 32.00", extra[1])
                self.assertEqual(joint["panels"][0]["rows"][0][0], "High")
                self.assertIn("first overlap is at rank 2", fixtures.slide(joint))
                self.assertEqual(joint["insights"].count(extra), 1)
                self.assertEqual(joint["inquiry"].count(extra), 1)
                self.assertEqual(data, saved)

    def test_primary_order_is_preserved_and_separate_goals_stay_separate(self):
        data = self.files.build(THREE)
        r = decision.local_report(data, "哪个商品利润最高且销量最高且销售额最高？")
        self.assertEqual(r["focus"]["metric"], "profit")
        self.assertIn("Thin 的推算利润第 1 名、销量第 3 名、销售额第 3 名", r["insights"][1][1])
        self.assertIn("Middle，推算利润 32.00、销量 8.00、销售额 96.00", r["insights"][1][1])
        r = decision.local_report(data, "哪个商品销量最高，哪个商品利润最高？")
        self.assertTrue(r["context"]["inquiry"]["independent"])
        self.assertNotIn("first overlap", fixtures.words(r))

    def test_wide_opposite_rankings_use_all_products(self):
        # Quantity falls from 201 to 1. Profit increases exactly from 1 to 201.
        header = [*fixtures.HEADER[:-1], "TotalCost"]
        rows = [[DAY, f"Item{i}", 202-i, 300, 0, 300*(202-i)-i] for i in range(1, 202)]
        data = self.files.build(rows, header=header)
        r = decision.local_report(data, JOINT)
        self.assertIn("推算利润第 201 名", fixtures.words(r, 1))
        self.assertIn("前 101 名（含并列）才有交集，涉及 Item101，销量 101.00、推算利润 101.00", fixtures.words(r, 1))
        for p in r["panels"]:
            self.assertEqual((p["groups"], len(p["rows"])), (201, 10))
            self.assertNotIn("Item101", [row[0] for row in p["rows"]])

    def test_primary_tie_or_reversed_objective_is_not_a_new_shortlist(self):
        tied = self.files.build([*THREE, [DAY, "Also", 10, 12, 0, 7]])
        for data, question in ((tied, JOINT), (self.files.build(THREE), "哪个商品销量最高且利润最低？")):
            r = decision.local_report(data, question)
            self.assertNotIn("first overlap", fixtures.words(r))
            self.assertNotIn("试点", fixtures.words(r, 1))

    def test_positive_intersection_includes_all_ties(self):
        rows = [*THREE, [DAY, "Equal", 8, 12, 0, 8]]
        r = decision.local_report(self.files.build(rows), JOINT)
        self.assertIn("推算利润第 4 名", fixtures.words(r, 1))
        self.assertIn("前 2 名（含并列）才有交集，涉及 2 款商品", fixtures.words(r, 1))
        r = decision.local_report(self.files.build([row[:-1] + [14] for row in THREE]), JOINT)
        self.assertIn("没有一款商品在这些指标上都为正", fixtures.words(r, 1))
        self.assertNotIn("first overlap", fixtures.words(r))

    def test_bad_tail_or_totals_do_not_authorize_an_overlap(self):
        for condition in ("cropped", "duplicate", "count", "not-finite", "total", "cost"):
            with self.subTest(condition=condition):
                data = self.files.build(THREE)
                target = next(p for p in data["panels"] if p["metric"] == "profit" and p["by"] == "item")
                draft = self.draft(data)
                if condition == "cropped":
                    target["rows"].pop()
                elif condition == "duplicate":
                    target["rows"][-1][0] = target["rows"][0][0]
                elif condition == "count":
                    target["rows"][-1][2] += 1
                elif condition == "not-finite":
                    target["rows"][-1][1] = "NaN"
                elif condition == "total":
                    target["value"] = "0"
                else:
                    cost = next(p for p in data["panels"] if p["metric"] == "cost" and p["by"] == "item")
                    cost["rows"][-1][1] = str(Decimal(cost["rows"][-1][1]) + 1)
                    cost["value"] = str(Decimal(cost["value"]) + 1)
                investigate(draft, data, {}, enabled=True)
                self.assertIn("合计和舍入差异", fixtures.words(draft, 1))
                self.assertNotIn("first overlap", fixtures.words(draft))

    def test_missing_cost_and_partial_dates_never_produce_combined_candidate(self):
        for rows, expected in (([*THREE, [DAY, "Other", 2, 12, 0, ""]], "部分商品缺成本"),
                               ([*THREE, ["2025-01-02", "Thin", 1, 12, 0, 2]], "在售日期")):
            r = decision.local_report(self.files.build(rows), "哪个商品销量最多，建议主推哪款？")
            self.assertIn(expected, fixtures.words(r, 1))
            self.assertNotIn("first overlap", fixtures.words(r))
            self.assertNotIn("试点", fixtures.words(r, 1))

    def test_reversals_reorder_the_same_retained_population(self):
        rows = [[DAY, "Wide", 12, 5], [DAY, "Wide", -8, 5], [DAY, "Tall", 7, 10], [DAY, "Base", 5, 8]]
        data = self.files.build(rows, header=["Date", "Product", "Quantity", "UnitPrice"])
        parent = decision.local_report(data, "哪个商品销量最多？")
        original = deepcopy(parent)
        r = decision.local_report(data, "为什么推荐它？", parent)
        self.assertIn("Wide 的销量第 1 名、净额第 3 名", fixtures.words(r, 1))
        self.assertIn("在售日期", fixtures.words(r, 1))
        self.assertNotIn("first overlap", fixtures.words(r))
        self.assertEqual(r["context"]["filters"], {})
        self.assertEqual(parent, original)

    def test_switch_from_business_choice_to_amount_keeps_only_observed_positions(self):
        rows = [[DAY, "Wide", 12, 5], [DAY, "Wide", -8, 5], [DAY, "Tall", 7, 10], [DAY, "Base", 5, 8]]
        data = self.files.build(rows, header=["Date", "Product", "Quantity", "UnitPrice"])
        first = decision.local_report(data, "哪款商品收益最高？推荐继续卖哪款？")
        volume = decision.local_report(data, "改按销量排名", first)
        sales = decision.local_report(data, "改按销售额呢？", volume)
        self.assertIn("Wide 的销量第 1 名、净额第 3 名", fixtures.words(volume, 1))
        self.assertIn("Tall 的净额第 1 名、销量第 2 名", fixtures.words(sales, 1))
        for reply in (volume, sales):
            self.assertNotIn("financial", reply["context"])
            self.assertNotIn("候选", fixtures.words(reply, 1))
            self.assertNotIn("shortlist", fixtures.words(reply))
            self.assertIn("请按相同的在售日期复核名次", fixtures.words(reply, 1))
            self.assertNotIn("排除记录", fixtures.words(reply, 1))

    def test_disabled_and_unrelated_lead_are_unchanged(self):
        data = self.files.build(THREE)
        draft = self.draft(data)
        saved = deepcopy(draft)
        investigate(draft, data, {}, enabled=False)
        self.assertEqual(saved, draft)
        draft["focus"]["metric"] = "unit_cost"
        saved = deepcopy(draft)
        investigate(draft, data, {}, enabled=True)
        self.assertEqual(saved, draft)
