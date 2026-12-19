"""F2. Shared cases exercise the actual upload model, not the suggestion helper."""
import json
from pathlib import Path
import unittest

from backend.datasets.models import Column
from backend.product_facade.column_roles import POLICY, evidence, validate_mapping
from backend.product_facade.models import DatasetUploadMetadata

ROOT = Path(__file__).resolve().parents[1]


class HeaderContractTests(unittest.TestCase):
    def test_policy_has_no_drift(self):
        self.assertEqual(json.loads((ROOT/"frontend/studio/header-policy.json").read_text()), POLICY)

    def test_shared_cases(self):
        rows = json.loads((ROOT/"tests/header_contract.json").read_text())
        self.assertEqual(len(rows), 30)
        for name, role, unit, allowed in rows:
            with self.subTest(name=name):
                columns = [Column(name="date", kind="date", role="date", required=True)]
                if role != "revenue":
                    columns.append(Column(name="order_id", kind="text", role="order_id", required=True))
                columns.append(Column(name=name, kind="money", role=role, required=True, unit=unit))
                args = dict(dataset_name="Trial", filename="trial.csv", columns=tuple(columns))
                if allowed:
                    DatasetUploadMetadata(**args)
                else:
                    with self.assertRaises(ValueError):
                        DatasetUploadMetadata(**args)

    def test_symbols_are_not_currency_defaults(self):
        for name in ("Total $", "应结（￥）", "金额", "Expected"):
            self.assertFalse(evidence(name).unit)
        self.assertEqual(evidence("Paid USD/EUR").issue, "currency")
        self.assertEqual(evidence("销售额（人民币）").unit, "CNY")

    def test_no_legacy_promotion(self):
        generic = Column(name="Order ID")
        validate_mapping([generic])
        self.assertNotIn("role", generic.model_dump())
        with self.assertRaises(ValueError):
            validate_mapping([Column(name="amount (JPY)", kind="money", unit="USD")])

    def test_type_compatible_swaps_and_non_money_units(self):
        for name, role in (("order_id", "region"), ("地区", "order_id"),
                           ("date_USD", "date"), ("Paid", "date")):
            cols = [Column(name=name, role=role, kind="date" if role=="date" else "text", required=True)]
            if role != "date":
                cols.append(Column(name="date", kind="date", role="date", required=True))
            cols.append(Column(name="Amount", kind="money", role="due" if role=="order_id" else "revenue",
                               unit="USD", required=True))
            with self.assertRaises(ValueError):
                validate_mapping(cols)

    def test_prefix_mixed_currency_and_compound_roles(self):
        for name in ("PLN Amount Due", "Paid USD/PLN", "Remittance_CZK"):
            self.assertEqual(evidence(name).issue, "unsupported")
        self.assertEqual(evidence("应结算金额（人民币）").role, "due")
        self.assertFalse(evidence("应结算金额（人民币）").issue)

    def test_legacy_preview_fails_before_exposing_conflicting_metadata(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from backend.product_facade.datasets import AuthorizedDatasetProductService, ProductFacadeFailure

        service = Mock()
        service._revision_row.return_value = (None, "asset")
        col = Column(name="Due (AUD)", kind="money", unit="USD")
        service._load.return_value = SimpleNamespace(tables=[SimpleNamespace(columns=[col])])
        with self.assertRaises(ProductFacadeFailure) as failure:
            AuthorizedDatasetProductService.preview(service, None, None, None)
        self.assertEqual(failure.exception.code, "product_resource_unavailable")
