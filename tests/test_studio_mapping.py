"""Explicit Studio mapping and legacy contract compatibility."""
import unittest
from backend.datasets.models import Column
from backend.product_facade.column_roles import suggest
from backend.product_facade.models import DatasetUploadMetadata


class MappingTests(unittest.TestCase):
    def test_no_change_to_legacy_digests(self):
        self.assertEqual(Column(name="A").model_dump(), dict(name="A", kind="text", unit=None, required=False))

    def test_header_evidence_only(self):
        self.assertEqual(suggest("销售额 (CNY)"), ("revenue", "CNY"))
        self.assertEqual(suggest("revenue"), ("revenue", ""))
        self.assertEqual(suggest("price"), ("", ""))

    def test_contradictory_units(self):
        with self.assertRaises(ValueError):
            DatasetUploadMetadata(dataset_name="sales", filename="sales.csv", columns=(
                Column(name="日期", role="date", kind="date", required=True),
                Column(name="Sales_USD", role="revenue", kind="money", unit="EUR", required=True)))
