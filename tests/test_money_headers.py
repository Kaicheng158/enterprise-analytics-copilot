"""Check the contract independently from parsing the submitted CSV and XLSX bytes."""

import json
from pathlib import Path
from unittest import TestCase

from backend.datasets.models import Column, FileSpec, ParseSettings
from backend.datasets.parser import ParseFailure, parse_core
from backend.product_facade.models import DatasetUploadMetadata
from scripts.verify_regions import data


def cases():
    return json.loads(Path(__file__).with_name("money_headers.json").read_text())


def extra():
    return json.loads(Path(__file__).with_name("money_combinations.json").read_text())


def money_rows(header, role, unit):
    rows = [["date", header], ["2023-11-02", "18.75"]]
    cols = [Column(name="date", role="date", kind="date", required=True),
            Column(name=header, role=role, kind="money", required=True, unit=unit)]
    if role != "revenue":
        rows[0].insert(0, "order_id")
        rows[1].insert(0, "101")
        cols.insert(0, Column(name="order_id", role="order_id", kind="text", required=True))
    return rows, tuple(cols)


class MoneyHeaderTests(TestCase):
    def test_contract(self):
        vectors = cases()
        self.assertEqual((len(vectors), sum(v[-1] for v in vectors)), (80, 24))
        for i, (name, role, unit, allowed) in enumerate(vectors + extra()):
            with self.subTest(case=i):
                _, cols = money_rows(name, role, unit)
                try:
                    meta = DatasetUploadMetadata(filename="trial.csv", dataset_name="Trial", columns=cols)
                except ValueError:
                    self.assertFalse(allowed)
                else:
                    self.assertTrue(allowed)
                    self.assertEqual(meta.columns, cols)

    def test_parse(self):
        for fmt in ("csv", "xlsx"):
            for i, (name, role, unit, allowed) in enumerate(cases() + extra()):
                with self.subTest(fmt=fmt, case=i):
                    rows, cols = money_rows(name, role, unit)
                    spec = FileSpec(project_id="test", dataset_id="trial", filename="trial."+fmt, columns=cols)
                    raw = data["encode"](rows, fmt)
                    try:
                        parsed = parse_core(raw, spec, ParseSettings(enabled=True))
                    except ParseFailure as error:
                        self.assertFalse(allowed)
                        self.assertEqual(error.code, "invalid_contract")
                    else:
                        self.assertTrue(allowed)
                        self.assertEqual(parsed.tables[0].columns, cols)
                        self.assertEqual(parsed.tables[0].rows[0][-1].value, "18.75")
