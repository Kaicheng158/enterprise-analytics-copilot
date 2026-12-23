"""Synthetic quality decisions independent of source row and column labels."""

import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import quality
from backend.local_tables.reader import Stop, tables


def ignore(*_):
    pass


HEADER = ["Date", "Quantity", "Unit Price", "Customer ID", "Order ID", "Product", "Memo"]
SALE = ["2026-01-01", "2", "10", "C-41", "O-15", "S", "private note"]


def records(*rows):
    return [(n, row, set()) for n, row in enumerate(rows, 1)]


class ImportQualityTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.csv"

    def write(self, *rows):
        with self.path.open("w", newline="") as stream:
            csv.writer(stream).writerows(rows)

    def read(self, options):
        return [(n, row) for i, _, rows in tables(self.path, [0], ignore)
                for n, row, _ in quality.filtered(rows, i, options)]

    def test_multiple_items_anonymous_sales_and_extra_copies(self):
        alternative = SALE[:5] + ["B", "private note"]
        other_note = SALE[:-1] + ["another note"]
        anonymous = SALE[:3] + ["", ""] + SALE[5:]
        missing = [SALE[0], ""] + SALE[2:]
        spaced = [SALE[0], " 2 "] + SALE[2:]
        self.write(HEADER, SALE, SALE, SALE, alternative, other_note, anonymous, missing,
                   missing, [], ["  ", ""], spaced)
        source = self.path.read_bytes()
        stats = quality.scan(self.path, [0], ignore)
        self.assertEqual(stats, dict(total=9, blanks=2, trimmed=2, missing=4, missingRows=3,
                                     duplicates=2, incomplete=2, fields={"order": 1, "client": 1, "units": 2},
                                     idGaps={"client": 1, "order": 1},
                                     duplicateGaps={"client": 0, "order": 0}))
        for value in SALE:
            if len(value) > 3:
                self.assertNotIn(value, json.dumps(stats))
        self.assertEqual([n for n, _ in self.read(set())], [*range(1, 10), 12])
        self.assertEqual([n for n, _ in self.read({"incomplete"})], [*range(1, 8), 12])
        self.assertEqual([n for n, _ in self.read({"duplicates"})], [1, 2, 5, 6, 7, 8, 9, 12])
        self.assertEqual(self.read({"incomplete", "duplicates"}), [
            (1, HEADER), (2, SALE), (5, alternative), (6, other_note), (7, anonymous), (12, SALE)])
        self.assertEqual(self.path.read_bytes(), source)

    def test_optional_id_gaps_after_filtering_and_ragged_trailing_cells(self):
        self.write(["Date", "Quantity", "Price", "Customer ID", "Order ID", "Memo"],
                   ["2026-01-01", "2", "5", "", "R"],
                   ["2026-01-01", "2", "5", "", "R", ""],
                   ["2026-01-01", "3", "5", "A"],
                   ["2026-01-01", "3", "5", "A", "", ""],
                   ["2026-01-01", "", "5"],
                   ["2026-01-02", "3", "5", "A", ""])
        stats = quality.scan(self.path, [0], ignore)
        self.assertEqual(stats["fields"], {"units": 1, "client": 3, "order": 4})
        self.assertEqual(stats["idGaps"], {"client": 2, "order": 3})
        self.assertEqual(stats["duplicateGaps"], {"client": 1, "order": 1})
        self.assertEqual(stats["duplicates"], 2)
        self.assertEqual([n for n, _ in self.read({"incomplete", "duplicates"})], [1, 2, 4, 7])

    def test_missing_and_zero_are_distinct_and_malformed_numerics_survive(self):
        self.write(["Monthly sales extract"], ["Date", "Sales", "Customer ID", "Region"],
                   ["2026-01-01", "0"], ["", "12", "C", "G"], ["2026-01-01", "?", "C", "G"])
        stats = quality.scan(self.path, [0], ignore)
        self.assertEqual(stats["fields"], {"date": 1, "client": 1, "group": 1})
        self.assertEqual(stats["incomplete"], 1)
        self.assertEqual(self.read({"incomplete"})[2:], [
            (3, ["2026-01-01", "0", "", ""]), (5, ["2026-01-01", "?", "C", "G"])])

    def test_formula_values_are_never_deduplicated_or_silently_skipped(self):
        rows = records(HEADER, SALE) + [(3, SALE, {2}), (4, SALE, {2})]
        with patch.object(quality, "tables", return_value=[(0, "xlsx", rows)]):
            self.assertEqual(quality.scan(self.path, [0], ignore)["duplicates"], 0)
        self.assertEqual(list(quality.filtered(rows, 0, {"duplicates"})), rows)
        with self.assertRaisesRegex(Stop, "missing"):
            list(quality.filtered(rows + [(5, ["", ""], {1})], 0, {"incomplete"}))

    def test_different_sheets_and_bounds_before_exclusions(self):
        inputs = [(i, "xlsx", records(HEADER, SALE, SALE)) for i in range(2)]
        with patch.object(quality, "tables", return_value=inputs):
            stats = quality.scan(self.path, [0, 1], ignore)
            self.assertEqual((stats["duplicates"], stats["total"]), (2, 4))
            with patch.object(quality, "MAX_ROWS", 3), self.assertRaisesRegex(Stop, "limit"):
                quality.scan(self.path, [0, 1], ignore)
        with patch.object(quality, "MAX_ROWS", 1), self.assertRaisesRegex(Stop, "limit"):
            list(quality.filtered(inputs[0][2], 0, {"duplicates"}))

    def test_schema_and_selection_errors_remain_closed(self):
        for rows, code in [
            (records(["Date", "Sales", "Revenue"], SALE), "ambiguous"),
            (records(HEADER, SALE + ["unexpected"]), "schema"),
            (records(HEADER, [""] * 65), "limit"),
            (records(HEADER, []), "schema"),
            ([(33, HEADER, set()), (34, SALE, set())], "schema"),
        ]:
            with self.subTest(code=code), self.assertRaisesRegex(Stop, code):
                list(quality.filtered(rows, 0, {"incomplete", "duplicates"}))
        with self.assertRaisesRegex(Stop, "selection"):
            list(quality.filtered(records(HEADER, SALE), 0, {"invented"}))

    def test_excel_literals_and_per_sheet_required_values(self):
        from scripts.verify_table_brief import workbook
        from backend.local_tables.engine import analyze

        path = self.path.with_suffix(".xlsx")
        changed = SALE[:-1] + [" private note "]
        workbook(path, [[HEADER, SALE, changed, SALE], [["Date", "Sales"], ["2025-01-01", ""]]])
        stats = quality.scan(path, [0, 1], ignore)
        self.assertEqual(stats["unusable"], [2])
        self.assertEqual((stats["duplicates"], stats["trimmed"]), (1, 1))
        result = analyze(path, [0], ignore, row_filter=lambda rows, i: quality.filtered(rows, i, {"duplicates"}))
        self.assertEqual(result["rows"], 2)

    def test_two_representations_of_sales_cannot_combine(self):
        from scripts.verify_table_brief import workbook
        from backend.local_tables.engine import analyze

        path = self.path.with_suffix(".xlsx")
        workbook(path, [[["Date", "Quantity", "List Price", "Item"], ["2026-01-01", 1, 10, "A"]],
                        [["Date", "Sales", "Item"], ["2026-01-01", 10, "A"]]])
        with self.assertRaisesRegex(Stop, "ambiguous"):
            analyze(path, [0, 1], ignore, row_filter=lambda rows, i: quality.filtered(rows, i, set()))

    def test_conditional_required_fields(self):
        for header, row, incomplete in [
            (["Sales", "Region", "Unit Price"], ["100", "G", ""], 0),
            (["Sales", "Region", "Unit Price", "Quantity"], ["100", "G", "", "2"], 1),
            (["Sales", "Region", "Age"], ["100", "G", ""], 1),
            (["Date", "Product", "List Price", "Quantity", "Discount"],
             ["2026-01-01", "A", "20", "2", ""], 1),
            (["Shipment ID", "Transport Mode", "Total Landed Cost"], ["", "Air", "5"], 1),
        ]:
            with self.subTest(header=header):
                self.write(header, row)
                self.assertEqual(quality.scan(self.path, [0], ignore)["incomplete"], incomplete)
