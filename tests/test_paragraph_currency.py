"""Aliases must behave identically on both import paths."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.datasets.models import FileSpec, ParseSettings
from backend.datasets.parser import ParseFailure, parse_core
from backend.local_tables.engine import analyze
from backend.local_tables.reader import Stop
from backend.product_facade.models import DatasetUploadMetadata
from tests.test_money_headers import money_rows, data
from tests.test_paragraph import source

VECTORS = json.loads(Path(__file__).with_name("paragraph_currency.json").read_text())


class CurrencyTests(TestCase):
    def test_aliases(self):
        for i, (name, role, unit, valid) in enumerate(VECTORS):
            rows, columns = money_rows(name, role, unit)
            for fmt in ("csv", "xlsx"):
                with self.subTest(case=i, fmt=fmt, path="contract"):
                    try:
                        DatasetUploadMetadata(filename="x."+fmt, dataset_name="Trial", columns=columns)
                    except ValueError:
                        self.assertFalse(valid)
                    else:
                        self.assertTrue(valid)
                with self.subTest(case=i, fmt=fmt, path="bound"):
                    spec = FileSpec(project_id="test", dataset_id="trial", filename="x."+fmt, columns=columns)
                    try:
                        parsed = parse_core(data["encode"](rows, fmt), spec, ParseSettings(enabled=True))
                    except ParseFailure:
                        self.assertFalse(valid)
                    else:
                        self.assertTrue(valid)
                        self.assertEqual(parsed.tables[0].rows[0][-1].value, "18.75")
                with self.subTest(case=i, fmt=fmt, path="raw"), TemporaryDirectory() as tmp:
                    f = source(Path(tmp)/("trial."+fmt), [["2024-01-01", "North", "18.75"]], name)
                    # Automatic import has no user override. It must preserve the declared USD.
                    try:
                        result = analyze(f, [0], lambda *_: None)
                    except Stop:
                        self.assertFalse(valid or unit != "USD")
                    else:
                        self.assertTrue(valid or unit != "USD")
                        self.assertEqual(result["currency"], "USD")
                        self.assertEqual(result["panels"][0]["value"], "18.75")
