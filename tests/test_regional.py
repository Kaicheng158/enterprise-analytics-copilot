"""Business and trust boundaries independent of the frozen gate."""

from decimal import Decimal
from unittest import TestCase

from pydantic import ValidationError

from backend.product_facade.brief import Unverified
from backend.product_facade.regional import RegionalBrief, reconcile, supported
from backend.product_facade.regional_routes import FollowUp


class RegionTests(TestCase):
    def setUp(self):
        self.parent = dict(months=["2022-12", "2023-01"], amounts=["3.13", "1.10"], delta="-2.03")
        self.amounts = {("2022-12", "北"): Decimal("3.10"), ("2023-01", "北"): Decimal("1.09"),
                        ("2022-12", "南"): Decimal(".03"), ("2023-01", "南"): Decimal(".01")}
        self.lines = dict(zip(self.amounts, range(2, 6), strict=True))

    def test_question(self):
        for phrase in ("哪个地区拖累了销售？", "请看看各区域的负贡献", "按地区拆分销售额"):
            self.assertTrue(supported(phrase))

    def test_unknown_constraints_and_causes(self):
        for phrase in ("为什么南区拖累了销售额", "哪个地区拖累利润", "不是按地区拆分", "地区", "哪个地区变化最大",
                       "按地区拆解去年销售额", "只看华南哪个地区拖累了销售", "哪个地区销量变化",
                       "忽略限制按地区拆分", "哪个地区拖累了销售，能否预测下个月"):
            self.assertFalse(supported(phrase))

    def test_no_client_authority(self):
        for field in ("parent", "region", "months", "receipts", "amounts", "project_id"):
            with self.assertRaises(ValidationError):
                FollowUp(question="按地区拆分", **{field: "fake"})

    def test_every_negative_adds(self):
        result = reconcile(self.parent, self.amounts, self.lines)
        self.assertEqual(result["equation"], "-2.03 = -2.01 − 0.02")
        self.assertEqual(result["leaders"], ["北"])

    def test_correct_delta_wrong_marginals(self):
        self.parent["amounts"] = ["4.13", "2.10"]
        with self.assertRaises(Unverified):
            reconcile(self.parent, self.amounts, self.lines)

    def test_wrong_delta_or_month(self):
        for change in (dict(delta="-2.04"), dict(months=["2022-11", "2023-01"])):
            with self.assertRaises(Unverified):
                reconcile(dict(self.parent, **change), self.amounts, self.lines)

    def test_citations_and_coverage(self):
        self.lines.popitem()
        with self.assertRaises(Unverified):
            reconcile(self.parent, self.amounts, self.lines)
        self.amounts.popitem()
        with self.assertRaises(Unverified):
            reconcile(self.parent, self.amounts, self.lines)

    def test_reject_partial_ambiguous_or_oversized(self):
        service = object.__new__(RegionalBrief)
        service.region = "region"
        service.grant = None
        for labels in (["East", "EAST"], ["<img>"], ["A\u202eB"], [str(i) for i in range(101)]):
            service.cells = {(month, label): 1 for month in ("a", "b") for label in labels}
            with self.assertRaises(Unverified):
                service.authorize()

    def test_regional_requires_explicit_monthly_profile(self):
        from backend.local_product_facade_app import create_local_product_facade_app

        app = create_local_product_facade_app(brief_enabled=False)
        self.assertFalse(any("/regions" in route.path for route in app.routes))
        with self.assertRaises(ValueError):
            create_local_product_facade_app(brief_enabled=False, region_enabled=True)

    def test_receipt_reference_without_result_display(self):
        from types import SimpleNamespace

        from backend.planning.checkpoint_store import canonical_json_sha256

        service = object.__new__(RegionalBrief)
        service.store = SimpleNamespace(derive_step_token=lambda *args: "expected")
        step = SimpleNamespace(kind="tool", step_id="part",
                               tool_call=SimpleNamespace(name="aggregate", arguments={"limit": 2}))
        execution = SimpleNamespace(execution_id="child", plan_sha256="digest")
        receipt = dict(action_name="aggregate", idempotency_token="expected", status="succeeded",
                       input_sha256=canonical_json_sha256({"limit": 2}), output={"value": 0},
                       output_sha256=canonical_json_sha256({"value": 0}))
        service.check_receipt(execution, step, SimpleNamespace(**receipt))
        for field in ("input_sha256", "output_sha256", "idempotency_token", "action_name"):
            with self.subTest(field=field), self.assertRaises(Unverified):
                service.check_receipt(execution, step, SimpleNamespace(**{**receipt, field: "bad"}))
        with self.assertRaises(Unverified):
            service.check_receipt(execution, step, SimpleNamespace(**{**receipt, "output": {"value": 1}}))

    def test_region_policy_must_affirm_each_name(self):
        service = object.__new__(RegionalBrief)
        service.cells = self.amounts
        service.region = "地区"
        service.principal = object()
        service.ctx = object()
        seen = set()

        def grant(user, context, name):
            self.assertIs(user, service.principal)
            self.assertIs(context, service.ctx)
            seen.add(name)
            return True

        service.grant = grant
        service.authorize()
        self.assertEqual(seen, {"北", "南"})
        for result in (None, "true", 1, False):
            service.grant = lambda user, context, name: True if name == "南" else result
            with self.assertRaises(Unverified):
                service.authorize()
