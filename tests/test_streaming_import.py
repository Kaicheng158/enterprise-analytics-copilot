"""Synthetic import invariants for the combined quality and analysis pass."""

import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from backend.local_tables import engine, quality, reader, worker
from scripts.verify_table_brief import workbook


SALES = ["Date", "Product", "Quantity", "Price", "Revenue", "Memo"]
A = ["2026-01-01", " Tea ", 2, 10, 20, "Note"]
B = ["2026-01-02", "Coffee", 1, 30, 30]
MISSING = ["2026-01-03", "Coffee", "", 5, 45]
PRICE = ["Date", "Product", "Quantity", "ListPrice", "Discount", "MaterialCost"]
TEA = ["2026-01-01", "Tea", 10, 20, 0, 12]
COFFEE = ["2026-01-01", "Coffee", 5, 20, 0, 10]


def ignore(*args):
    pass


class StreamingImportTests(TestCase):
    def source(self, fmt, *sheets):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.folder / ("input." + fmt)
        if fmt == "xlsx":
            workbook(self.file, sheets)
        else:
            self.assertEqual(len(sheets), 1)
            with self.file.open("w", newline="") as stream:
                csv.writer(stream).writerows(sheets[0])
        self.indexes = list(range(len(sheets)))
        worker.write(self.folder / "selection", self.indexes)
        self.bind()

    def bind(self):
        self.digest = sha256(self.file.read_bytes()).hexdigest()
        worker.write(self.folder / "meta", dict(format=self.file.suffix[1:], digest=self.digest, prepare=True))

    def process(self, stage, *, passes=1, **decision):
        if decision:
            worker.write(self.folder / "decision", decision)
        # Count physical XLSX sheet opens even if an extra traversal bypasses
        # the aggregator. Inputs are already selected to omit discovery probes.
        opened = []
        original = ZipFile.open

        def tracked(z, name, *args, **kwargs):
            if isinstance(name, str) and name.startswith("xl/worksheets/"):
                opened.append(name)
            return original(z, name, *args, **kwargs)

        with patch.object(quality, "tables", wraps=quality.tables) as audit, \
                patch.object(engine, "tables", wraps=engine.tables) as replay, \
                patch.object(ZipFile, "open", tracked):
            worker.run(self.folder)
        self.assertEqual((audit.call_count, replay.call_count), (1, passes - 1))
        if self.file.suffix == ".xlsx":
            self.assertEqual(opened, [f"xl/worksheets/t{i + 1}.xml" for i in self.indexes] * passes)
        result = json.loads((self.folder / "progress").read_bytes())
        self.assertEqual(result["stage"], stage)
        self.assertEqual(result["quality"], quality.scan(self.file, self.indexes, ignore))
        if stage == "review":
            self.assertFalse((self.folder / "report").exists())
            return result
        raw = (self.folder / "report").read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), result["checksum"])
        actual = json.loads(raw)
        # Reference path retains two distinct passes and original row numbers.
        options = set(result["excluded"])
        expected = engine.analyze(
            self.file, self.indexes, ignore,
            row_filter=lambda rows, index: quality.filtered(rows, index, options),
            withhold_order_fees=result["quality"].get("orderFeeConflict", False),
        )
        expected.update(basis=worker.BASIS, digest=self.digest,
                        preparation=dict(quality=result["quality"], excluded=sorted(options)))
        self.assertEqual(actual, json.loads(json.dumps(expected)))
        self.assertEqual(actual["rows"], result["rows"])
        return actual

    def rejected(self, reason, **decision):
        if decision:
            worker.write(self.folder / "decision", decision)
        with self.assertRaisesRegex(reader.Stop, f"^{reason}$"):
            worker.run(self.folder)
        self.assertFalse((self.folder / "report").exists())

    def test_clean_one_pass_both_formats_including_blank_and_preamble(self):
        for fmt in ("csv", "xlsx"):
            with self.subTest(fmt=fmt):
                self.source(fmt, [["Sales extract"], [], SALES, A, [], B])
                report = self.process("ready")
                source, = report["sources"]
                self.assertEqual((source["header"], source["start"], source["end"]), (3, 4, 6))
                self.assertEqual(report["cells"], [["2026-01", "", {"sales": "50"}, 2]])
                self.assertEqual(report["preparation"]["quality"]["trimmed"], 1)

    def test_review_then_keep_or_remove_uses_one_pass_per_launch(self):
        for fmt in ("csv", "xlsx"):
            for choice, total, rows in (("remove", "50", 2), ("keep", "70", 3)):
                with self.subTest(fmt=fmt, choice=choice):
                    self.source(fmt, [SALES, A, MISSING, [], A, B])
                    review = self.process("review")
                    stats = review["quality"]
                    self.assertEqual((stats["incomplete"], stats["duplicates"], stats["total"]), (1, 1, 4))
                    report = self.process("ready", ticket=review["ticket"], incomplete="exclude", duplicates=choice)
                    self.assertEqual(report["cells"], [["2026-01", "", {"sales": total}, rows]])
                    self.assertEqual(report["preparation"]["quality"], stats)
                    self.assertEqual(report["sources"][0]["end"], 6)

    def test_two_selected_sheets_validate_and_join_without_a_second_pass(self):
        driver = ["Date", "Product", "Quantity", "Users", "ConversionRate", "Frequency", "UnitsPerOrder"]
        self.source("xlsx", [PRICE, TEA, COFFEE],
                    [driver, COFFEE[:3] + [5, 1, 1, 1], TEA[:3] + [10, 1, 1, 1]])
        report = self.process("ready")
        self.assertEqual((report["rows"], report["links"]), (4, 2))
        self.assertEqual(report["cells"][0][2], {"sales": "300", "profit": "130"})

    def test_replay_only_for_fee_conflict_even_after_excluding_offending_line(self):
        for fmt in ("csv", "xlsx"):
            for excluded in (False, True):
                with self.subTest(fmt=fmt, excluded=excluded):
                    data = [PRICE + ["OrderFee", "OrderNo"], TEA + [10, "X"], COFFEE + [10, "Ｘ"]]
                    decision = {}
                    if excluded:
                        data[-1][2] = ""
                    self.source(fmt, data)
                    if excluded:
                        review = self.process("review")
                        decision = dict(ticket=review["ticket"], incomplete="exclude")
                    report = self.process("ready", passes=2, **decision)
                    self.assertTrue(report["preparation"]["quality"]["orderFeeConflict"])
                    self.assertIn("expense_unallocated", report["sources"][0]["fields"])
                    self.assertEqual(report["issues"]["order_grain"], 1 if excluded else 2)
                    self.assertFalse(any(p["metric"] == "profit" for p in report["panels"] + report["series"]))
                    self.assertEqual(report["cells"][0][2], {"sales": "200" if excluded else "300"})

    def test_stale_ticket_invalid_choices_and_unusable_sheet_never_publish(self):
        self.source("csv", [SALES, A, A, MISSING])
        stale = self.process("review")["ticket"]
        self.source("csv", [SALES, A, A, MISSING])
        fresh = self.process("review")["ticket"]
        self.assertNotEqual(fresh, stale)
        self.rejected("changed", ticket=stale, incomplete="exclude", duplicates="keep")
        for bad in (dict(incomplete="keep", duplicates="remove"), dict(incomplete="exclude"),
                    dict(incomplete="exclude", duplicates="invented")):
            self.rejected("selection", ticket=fresh, **bad)
        self.source("xlsx", [SALES, MISSING])
        review = self.process("review")
        self.assertEqual(review["quality"]["unusable"], [1])
        self.rejected("selection", ticket=review["ticket"], incomplete="exclude")
        self.source("csv", [SALES, A])
        self.rejected("changed", ticket=fresh, duplicates="remove")

    def test_confirmation_rechecks_data_after_apparent_duplicate_and_hidden_fee_conflict(self):
        # The final row is filtered out. The earlier identical fee still cannot be taken.
        self.source("xlsx", [PRICE + ["OrderFee", "OrderID"], TEA + [10, "X"], TEA + [10, "X"]])
        review = self.process("review")
        self.assertEqual(review["quality"]["duplicates"], 1)
        report = self.process("ready", passes=2, ticket=review["ticket"], duplicates="remove")
        self.assertEqual(report["rows"], 1)
        self.assertIn("expense_unallocated", report["sources"][0]["fields"])
        self.assertEqual(report["cells"][0][2], {"sales": "200"})

    def test_extra_or_missing_choices_cannot_change_clean_parts_of_a_report(self):
        self.source("csv", [SALES, A, MISSING])
        ticket = self.process("review")["ticket"]
        self.rejected("selection", ticket=ticket, incomplete="exclude", duplicates="keep")
        self.source("csv", [SALES, A, A])
        ticket = self.process("review")["ticket"]
        self.rejected("selection", ticket=ticket, incomplete="exclude", duplicates="remove")

    def test_tentative_error_waits_for_review_but_cannot_be_silenced(self):
        self.source("csv", [SALES, A, B[:4] + ["invalid"], A, MISSING])
        review = self.process("review")
        self.assertEqual((review["quality"]["duplicates"], review["quality"]["incomplete"]), (1, 1))
        self.rejected("number", ticket=review["ticket"], incomplete="exclude", duplicates="remove")

    def test_invalid_later_row_not_hidden_by_review_or_engine_failure(self):
        for early in (MISSING, B[:4] + ["invalid"]):
            with self.subTest(early=early):
                self.source("csv", [SALES, A, early, A + ["unexpected"]])
                self.rejected("schema")

    def test_later_sheet_type_error_wins_over_review_or_deferred_error(self):
        for early in (MISSING, B[:4] + ["invalid"]):
            with self.subTest(early=early):
                self.source("xlsx", [SALES, A, early], [PRICE, TEA])
                with ZipFile(self.file) as archive:
                    parts = {n: archive.read(n) for n in archive.namelist()}
                name = "xl/worksheets/t2.xml"
                old = b'<c r="F2" t="inlineStr"><is><t>12</t></is></c>'
                self.assertIn(old, parts[name])
                parts[name] = parts[name].replace(old, b'<c r="F2" t="d"><v>2026-01-05</v></c>')
                with ZipFile(self.file, "w") as archive:
                    for n, data in parts.items():
                        archive.writestr(n, data)
                self.bind()
                with self.assertRaises(engine.DateMeasure) as caught:
                    worker.run(self.folder)
                self.assertEqual((caught.exception.sheet, caught.exception.cell), (2, "F2"))
                self.assertFalse((self.folder / "report").exists())

    def test_changed_bytes_and_overlapping_families_fail_closed(self):
        self.source("csv", [SALES, A, MISSING])
        ticket = self.process("review")["ticket"]
        with self.file.open("a") as out:
            out.write("2026-02-01,changed,1,1,1\n")
        self.rejected("changed", ticket=ticket, incomplete="exclude")
        self.source("xlsx", [SALES, A], [PRICE, TEA])
        self.rejected("ambiguous")

    def test_incomplete_local_decision_never_reverts_to_no_decision(self):
        self.source("csv", [SALES, A])
        for raw in ("null", "[]", "{", "{}", '{"ticket": 1}'):
            with self.subTest(raw=raw):
                (self.folder / "decision").write_text(raw)
                with self.assertRaisesRegex(reader.Stop, "changed"):
                    worker.run(self.folder)
                self.assertFalse((self.folder / "report").exists())
