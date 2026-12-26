"""Bounded replay for cleaned pages from a verified Studio import."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import clean_view, preview, reader, worker
from scripts.verify_large_import import workbook


class CleanPageTests(TestCase):
    def prepare(self, fmt="csv"):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.path = folder / ("input." + fmt)
        if fmt == "xlsx":
            workbook(self.path, 129)
        else:
            self.path.write_text(
                "Title\nDate,Item,Revenue\n2026-01-01,A,10\n\n"
                "2026-01-01,A,10\n2026-01-02,B,\n2026-01-03,C,30\n"
                "2026-01-04,D,40\n2026-01-05,E,50\n2026-01-06,F,60\n"
            )
        self.digest = sha256(self.path.read_bytes()).hexdigest()
        worker.write(folder / "meta", dict(format=fmt, digest=self.digest, prepare=True))
        worker.write(folder / "selection", [0])
        worker.run(folder)
        review = json.loads((folder / "progress").read_bytes())
        self.assertEqual(review["stage"], "review")
        worker.write(folder / "decision", dict(ticket=review["ticket"], incomplete="exclude",
                                              duplicates="remove"))
        worker.run(folder)
        report = json.loads((folder / "report").read_bytes())
        self.plan = dict(sources=report["sources"], excluded=report["preparation"]["excluded"])
        self.source, = self.plan["sources"]
        self.read = []

        def tracked(records):
            for record in records:
                self.read.append(record[0])
                yield record

        def tables(*args, **kwargs):
            for index, encoding, records in reader.tables(*args, **kwargs):
                yield index, encoding, tracked(records)

        self.enterContext(patch.object(clean_view, "tables", tables))

    def page(self, **options):
        self.read.clear()
        return preview.build_page(self.path, self.digest, 1, [0], 0, preparation=self.plan, **options)

    def test_first_xlsx_page_reads_header_and_fifty_rows_only(self):
        self.prepare("xlsx")
        page = self.page()
        self.assertEqual(self.read, list(range(1, 52)))
        self.assertEqual(page["total_rows"], 127)
        self.assertEqual(page["source_rows"], list(range(2, 52)))
        self.assertEqual(self.page(offset=100)["source_rows"], list(range(102, 129)))
        self.assertEqual(self.read[-1], 130)

    def test_exclusions_apply_before_page_offset_and_keep_original_coordinates(self):
        self.prepare()
        page = self.page(offset=1, limit=2, column=1)
        self.assertEqual((page["total_rows"], page["source_rows"]), (5, [7, 8]))
        self.assertEqual(page["rows"], [["C", "30"], ["D", "40"]])
        self.assertEqual(self.read, list(range(1, 9)))
        self.assertEqual(self.page(offset=3, limit=2)["source_rows"], [9, 10])
        self.assertEqual(self.read, list(range(1, 11)))
        with self.assertRaisesRegex(reader.Stop, "^selection$"):
            self.page(offset=5)

    def test_inconsistent_prefix_or_source_bytes_never_return_a_page(self):
        self.prepare()
        original = self.source.copy()
        for change in (dict(start=4), dict(end=8), dict(rows=9), dict(rows=True)):
            self.source.update(original, **change)
            with self.subTest(change=change), self.assertRaisesRegex(reader.Stop, "^changed$"):
                self.page(limit=2)
        self.source.update(original)
        self.plan["sources"].append(self.source.copy())
        with self.assertRaisesRegex(reader.Stop, "^changed$"):
            self.page(limit=2)
        self.plan["sources"].pop()
        self.path.write_bytes(self.path.read_bytes().replace(b"F,60", b"F,70"))
        with self.assertRaisesRegex(reader.Stop, "^changed$"):
            self.page(limit=2)
        self.assertFalse(self.read)

    def test_exact_last_page_and_export_still_verify_last_source_coordinate(self):
        self.prepare()
        self.assertIn(b'"2026-01-06","F","60"', self.page(export="csv"))
        self.assertEqual(self.read, list(range(1, 11)))
        self.source["end"] += 1
        for options in (dict(offset=3, limit=2), dict(export="csv")):
            with self.subTest(options=options), self.assertRaisesRegex(reader.Stop, "^changed$"):
                self.page(**options)
            self.assertEqual(self.read, list(range(1, 11)))
