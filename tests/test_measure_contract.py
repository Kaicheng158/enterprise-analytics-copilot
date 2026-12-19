"""Synthetic non-additive and incompatible measure contract."""
import json
from pathlib import Path
import unittest

from backend.datasets.models import Column
from backend.product_facade.column_roles import validate_mapping
from backend.product_facade.models import DatasetUploadMetadata


class MeasureContractTests(unittest.TestCase):
    def test_explicit_roles(self):
        cases = json.loads(Path(__file__).with_name("measure_cases.json").read_text())
        self.assertEqual(len(cases), 26)
        for name, role, ok in cases:
            with self.subTest(name=name):
                cols = [Column(name="Date", kind="date", role="date", required=True),
                        Column(name=name, kind="money", role=role, required=True, unit="USD")]
                if role != "revenue":
                    cols.insert(0, Column(name="order_id", kind="text", role="order_id", required=True))
                args = dict(dataset_name="Test", filename="example.csv", columns=tuple(cols))
                if ok:
                    DatasetUploadMetadata(**args)
                    validate_mapping(cols)
                else:
                    with self.assertRaises(ValueError):
                        DatasetUploadMetadata(**args)
                    with self.assertRaises(ValueError):
                        validate_mapping(cols)

    def test_legacy_generic_does_not_become_revenue(self):
        old = Column(name="Cost", kind="money", unit="USD")
        validate_mapping([old])
        self.assertIsNone(old.role)
