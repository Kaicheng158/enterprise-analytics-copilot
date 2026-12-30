"""Whole-column date order must agree in suggestions, sales and retained weeks."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import operating_import as op
from scripts.verify_table_brief import workbook
from tests.test_import_adversity import digest, select
from tests.test_rolling_sales import KEY, TRANSACTIONS


class TransactionDates(TestCase):
    def source(self, dates, ext):
        directory = TemporaryDirectory(prefix="eac-transaction-dates-")
        self.addCleanup(directory.cleanup)
        path = Path(directory.name, "sales." + ext)
        rows = [TRANSACTIONS, *[[value, "A", i, "1.50"] for i, value in enumerate(dates, 1)]]
        if ext == "xlsx":
            workbook(path, [rows])
        else:
            with path.open("w", newline="", encoding="utf-8") as stream:
                csv.writer(stream).writerows(rows)
        return path

    def test_later_day_resolves_early_transactions_in_both_orders_and_iso(self):
        for pattern in ("1/{}/2026", "{}/1/2026", "2026-01-{:02d}"):
            for ext in ("csv", "xlsx"):
                with self.subTest(pattern=pattern, ext=ext):
                    path = self.source([pattern.format(day) for day in range(5, 26)], ext)
                    option = op.read(path, digest(path), None)["options"][0]
                    self.assertEqual((option["from"], option["through"]), ("2026-01-05", "2026-01-25"))
                    choices = dict(select(path), period="recent", basis="net")
                    rolling = dict(key=KEY, watch=[], prior="")
                    first = op.read(path, digest(path), choices, rolling=rolling)
                    self.assertEqual(first["report"]["summary"]["products"]["included"], 14)
                    state = first["rolling"]
                    choices.update(period="single", through="2026-01-25")
                    rolling.update(watch=state["watch"], prior=state["ids"])
                    last = op.read(path, digest(path), choices, rolling=rolling)
                    self.assertEqual(last["report"]["summary"]["products"]["included"], 7)
                    weeks = state["watched"] + last["rolling"]["watched"]
                    self.assertEqual([w["qty"] for w in weeks], [28, 77, 126])
                    self.assertEqual([w["net"] for w in weeks], [4200, 11550, 18900])

    def test_ambiguous_conflicting_and_impossible_dates_cannot_create_a_baseline(self):
        for dates in (["1/5/2026", "1/6/2026"], ["1/13/2026", "14/1/2026"],
                      ["1/13/2026", "2/30/2026"]):
            for ext in ("csv", "xlsx"):
                with self.subTest(dates=dates, ext=ext):
                    path = self.source(dates, ext)
                    option = op.inspect(path)["options"][0]
                    self.assertEqual(option["dateOrder"], "unresolved")
                    self.assertIsNone(option["from"])
                    self.assertIsNone(option["through"])
                    choices = dict(select(path), period="recent", basis="net")
                    result = op.read(path, digest(path), choices, rolling=dict(key=KEY, watch=[], prior=""))
                    self.assertIn("date", [gap[2] for gap in result["gaps"]])
                    self.assertFalse(result["report"]["summary"]["products"]["weeks"])
                    self.assertFalse(result["evidence"]["products"]["rows"])
                    self.assertNotIn("rolling", result)

    def test_mixed_native_and_text_dates_keep_one_range_and_validate_excluded_rows(self):
        path = self.source(["2026-01-01", "1/5/2026 9:40", "1/14/2026", "2026-01-25"], "xlsx")
        option = op.inspect(path)["options"][0]
        self.assertEqual((option["dateOrder"], option["from"], option["through"]),
                         ("mdy", "2026-01-01", "2026-01-25"))
        choices = dict(select(path), period="recent", basis="net")
        result = op.read(path, digest(path), choices)
        self.assertEqual([w["net"] for w in result["report"]["summary"]["products"]["weeks"]], [300, 450])
        path = self.source(["1/5/2026", "1/14/2026", "30/12/2025"], "csv")
        rejected = op.read(path, digest(path), choices)
        self.assertEqual(rejected["gaps"], [["products", "A4", "date"]])
        self.assertFalse(rejected["report"]["products"])
