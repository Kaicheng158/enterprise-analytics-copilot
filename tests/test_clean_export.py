"""Synthetic writer checks. No network, persisted files or live provider."""

import csv
import json
from io import BytesIO, StringIO
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

from backend.local_tables import clean_export
from backend.local_tables.clean_export import write_export
from backend.local_tables.reader import Stop, records


def sheet(name, header, *rows):
    return name, header, ((n, values, set()) for n, values in enumerate(rows, 2))


def export(fmt, *sheets):
    target = BytesIO()
    write_export(target, fmt, iter(sheets))
    return target.getvalue()


class CleanExportTests(TestCase):
    def test_csv_uses_studio_quotes_bom_and_crlf(self):
        raw = export("csv", sheet("A", ["名称", "Δ"], ["=1+1", "-1.233000"], ['a,"b"\nc', "0"]))
        self.assertEqual(raw, '\ufeff"名称","Δ"\r\n"\'=1+1","-1.233000"\r\n"a,""b""\nc","0"\r\n'.encode())

    def test_csv_formula_protection_also_covers_headers(self):
        risk = ["+a", "    @name", "-12+13", "\tcmd", "＝1", "＝SUM(1)", "\nX",
                "＋cmd", "－a", "＠cmd", "\ufeff=0", "\x00=1", "\rname", "-٠١"]
        raw = export("csv", sheet("A", risk, risk))
        rows = list(csv.reader(StringIO(raw.decode("utf-8-sig"), newline="")))
        self.assertEqual(rows, [["'" + v for v in risk]] * 2)

    def test_workbook_preserves_ids_blanks_and_precision_without_formulas(self):
        header = ["Order ID", "Revenue", "Date", "Product", "Note", "Other"]
        values = [
            ["001234", "-7.00", "2024-01-01", '=A1+"test"', "<f>1</f> & 次", ""],
            ["1234567890123456789", "1234567890123456", "", "42", "", ""],
            ["002", ".25", "43219", "+@name", "A\r\nB", ""],
        ]
        content = export("xlsx", ("Sheet1", header, ((i * 3, v, {1}) for i, v in enumerate(values, 1))))
        with ZipFile(BytesIO(content)) as z:
            self.assertIsNone(z.testzip())
            for part in z.namelist():
                root = ElementTree.fromstring(z.read(part))
                self.assertIsNone(root.find(".//{*}f"))
                self.assertIsNone(root.find(".//*[@TargetMode='External']"))
            path = "xl/worksheets/sheet1.xml"
            saved = list(records(z, path, {}, preserve=True))
            self.assertEqual(saved, [(i, row, set()) for i, row in enumerate([header, *values], 1)])
            root = ElementTree.fromstring(z.read(path))
            numbers = {c.get("r") for c in root.findall(".//{*}c") if c.find("{*}v") is not None}
            self.assertEqual(numbers, {"B2", "B4"})
            self.assertEqual(root.find(".//{*}autoFilter").get("ref"), "A1:F4")
            self.assertEqual(root.find(".//{*}pane").get("state"), "frozen")

    def test_sheets_consumed_in_order_unicode_and_collision_safe_names(self):
        names = ["Sales", "sales", "Sales (2)", "  ''  ", "History",
                 "🧭" * 20, 'A & "中文"', "'x:*\\/?[]'"]
        completed = []

        def rows(i):
            yield 42, ["2024-01-01", str(i)], set()
            completed.append(i)

        def sheets():
            for i, name in enumerate(names):
                self.assertEqual(len(completed), i)
                yield name, ["Date", "Sales"], rows(i)

        stream = BytesIO()
        write_export(stream, "xlsx", sheets())
        self.assertEqual(completed, list(range(8)))
        with ZipFile(stream) as z:
            wb = ElementTree.fromstring(z.read("xl/workbook.xml"))
            titles = [s.get("name") for s in wb.findall(".//{*}sheet")]
            self.assertEqual(len({t.casefold() for t in titles}), 8)
            self.assertEqual(titles[0], "Sales")
            self.assertEqual(titles[6], names[6])
            for name in titles:
                self.assertTrue(0 < len(name.encode("utf-16-le")) <= 62)
                self.assertNotEqual(name.casefold(), "history")
                self.assertNotRegex(name, r"[\\/*?:\[\]]|^'|'$")

    def test_excel_escapes_literal_codes_controls_and_full_column_width(self):
        header = ["Date", "Sales"] + [""] * 62
        row = ["2024-01-01", "20"] + [""] * 61 + ["_x0000_ & \x00\x07\t"]
        content = export("xlsx", sheet("A", header, row))
        with ZipFile(BytesIO(content)) as z:
            root = ElementTree.fromstring(z.read("xl/worksheets/sheet1.xml"))
            value = root.find(".//*[@r='BL2']/{*}is/{*}t")
            self.assertEqual(value.text, "_x005F_x0000_ & _x0000__x0007_\t")

    def test_invalid_requests_fail_without_returning_partial_data(self):
        cases = [("csv", []), ("xlsx", []), ("no", []),
                 ("csv", [sheet("A", ["x"]), sheet("B", ["x"])]),
                 ("xlsx", [sheet("A", ["x"])] * 9),
                 ("xlsx", [sheet("A", ["x"] * 65)]),
                 ("csv", [sheet("A", ["x"], ["ragged", "row"])]),
                 ("xlsx", [sheet("A", ["x"], ["\ud800"])])]
        for n, (fmt, sheets) in enumerate(cases):
            with self.subTest(case=n), self.assertRaises(Stop):
                export(fmt, *sheets)

    def test_tsv_retains_quoted_tabs_multiline_fields_and_formula_guards(self):
        raw = export("tsv", sheet("Test", ["@ID", "Sales"], ["+abc", "-1.25"], ['a,"b"\n\tc', ""]))
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf"\'@ID"\t"Sales"\r\n'))
        parsed = list(csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), delimiter="\t"))
        self.assertEqual(parsed, [["'@ID", "Sales"], ["'+abc", "-1.25"], ['a,"b"\n\tc', ""]])

    def test_json_retains_labeled_sheet_order_and_exact_string_values(self):
        header = ["", "Repeated", "Repeated", "名称", "Note"]
        values = ["00123", "9007199254740993", "-1.2345e-10", "", '公式\n"\t=1\0']
        names = ['\\test"\n', "同名", "同名"]
        result = export("json", *(sheet(n, header, values, ["=1+2"] * 5) for n in names))
        self.assertEqual(json.loads(result), {"sheets": [
            dict(name=n, headers=header, rows=[values, ["=1+2"] * 5]) for n in names
        ]})

    def test_zip_members_are_flat_unique_and_match_single_sheet_downloads(self):
        names = ["../../notes", "CON", ".\\folder/a.b", "同名", "同名", "sales\u202eexe", "🧭" * 75, "  "]
        for fmt in ("csv", "tsv"):
            def data(n):
                return sheet(names[n], ["Date", "Sales"], [str(n), "=1+2"])

            raw = export(fmt + ".zip", *(data(i) for i in range(len(names))))
            with self.subTest(fmt=fmt), ZipFile(BytesIO(raw)) as z:
                self.assertEqual(len(set(z.namelist())), len(names))
                self.assertIsNone(z.testzip())
                for i, name in enumerate(z.namelist()):
                    self.assertRegex(name, rf"^\d{{2}}-[\w -]+\.{fmt}$")
                    self.assertEqual(z.read(name), export(fmt, data(i)))

    def test_archives_bound_uncompressed_outputs_and_do_not_truncate(self):
        # Each member fits the cap alone, their uncompressed total would exceed it.
        with patch.object(clean_export, "MAX_EXPORT_BYTES", 100):
            for fmt in ("csv.zip", "tsv.zip"):
                with self.subTest(fmt=fmt), self.assertRaisesRegex(Stop, "export_size"):
                    export(fmt, *(sheet(n, ["x"], ["A" * 60]) for n in ["Sheet", "Other"]))

    def test_additional_formats_reject_empty_too_many_or_inconsistent_sheets(self):
        for fmt in ("tsv", "csv.zip", "tsv.zip", "json"):
            for data in ([], [sheet("A", ["x"])] * 9, [sheet("A", ["x"], ["1", "2"])]):
                with self.subTest(fmt=fmt, count=len(data)), self.assertRaises(Stop):
                    export(fmt, *data)
