"""Beyond the small workbook: guard the last row, not just the preview."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables import operating_import
from tests.test_import_adversity import BILL, INVOICE, LOT, STOCK, digest, select


class FullSnapshot(TestCase):
    def run_file(self, header, rows):
        with TemporaryDirectory() as folder:
            path = Path(folder, "scope.csv")
            with path.open("w", newline="", encoding="utf-8") as output:
                writer = csv.writer(output)
                writer.writerow(header)
                writer.writerows(rows)
            return operating_import.read(path, digest(path), select(path))

    def test_last_lot_biggest_with_all_ties_in_total(self):
        rows = [[str(i), *LOT[1:]] for i in range(2100)]
        rows[-1][4] = "200"
        doc = self.run_file(STOCK, rows)
        r = doc["report"]
        self.assertEqual(r["total"], 2100)
        self.assertEqual(r["findings"][0][:3], ["stale", "A · 2099", 1780000])
        self.assertEqual(doc["evidence"]["stock"]["rows"][0][0], 2101)
        self.assertEqual(doc["evidence"]["stock"]["total"], 2100)
        self.assertEqual(len(r["stock"]), 60)

    def test_duplicate_beyond_preview_invalidates_all(self):
        rows = [[str(i), *INVOICE[1:]] for i in range(2100)]
        rows[-1][0] = "3"
        doc = self.run_file(BILL, rows)
        self.assertEqual(doc["report"]["state"], "incomplete")
        self.assertEqual(doc["report"]["invoices"], [])
        self.assertEqual(doc["gaps"], [["invoices", "A2101", "duplicate"]])
        self.assertEqual(doc["evidence"]["invoices"]["rows"], [])

    def test_credit_reconciliation_and_disputes(self):
        rows = [[str(i), *INVOICE[1:]] for i in range(2100)]
        for r in rows[:-1]:
            r[5] = "yes"
        doc = self.run_file(BILL, rows)
        self.assertEqual(doc["report"]["total"], 1)
        self.assertEqual(doc["report"]["findings"][0][:3], ["overdue", "2099", 2001])
        rows[-1][4] = "50"
        bad = self.run_file(BILL, rows)
        self.assertEqual(bad["report"]["total"], 0)
        self.assertEqual(bad["report"]["state"], "incomplete")

    def test_latest_valid_purchase_and_unknown_separated(self):
        header = ["CustomerID", "PurchaseDate", "ValidPurchase", "RecordID"]
        rows = [[str(i), "2026-01-11", "yes", str(i)] for i in range(2050)]
        rows.extend([["a", "2025-01-01", "yes", "a1"], ["a", "2026-01-16", "no", "a2"],
                     ["b", "2025-01-01", "yes", "b1"], ["b", "2026-01-16", "yes", "b2"],
                     ["c", "2025-01-01", "no", "c1"]])
        doc = self.run_file(header, rows)
        self.assertEqual(doc["report"]["summary"]["customers"]["groups"], 2053)
        self.assertEqual(doc["report"]["findings"], [["late", "a", None, 382]])
        self.assertEqual(doc["report"]["missing"], ["customers"])
        self.assertEqual(doc["report"]["customers"][0]["rows"], [2052])
        self.assertIn([2052, *rows[-5]], doc["evidence"]["customers"]["rows"])
        rows[-1][-1] = "a1"
        bad = self.run_file(header, rows)
        self.assertEqual(bad["gaps"], [["customers", "D2056", "duplicate"]])
        self.assertFalse(bad["report"]["findings"])
