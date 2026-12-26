"""Read-count and value contracts for synthetic spreadsheets, without timing thresholds."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from backend.local_tables import reader
from scripts.verify_table_brief import workbook


DATA = "xl/worksheets/t1.xml"
OTHER = "xl/worksheets/t2.xml"
SST = "xl/sharedStrings.xml"
TEXT = '<si><r><t> A</t></r><r><t>商品 </t></r><rPh><t>ignored</t></rPh></si>'
BODY = ('<row r="9" spans="1:4"><c r="A9" t="s"><v>0</v></c>'
        '<c r="B9" s="1"><v>46027</v></c><c r="C9"><f>2+3</f><v>5</v></c>'
        '<c r="D9" t="b"><v>0</v></c></row>')


class WorkbookStreamTests(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "input.xlsx"
        workbook(self.path, [[["one"]], [["two"]]])
        with ZipFile(self.path) as z:
            self.parts = {name: z.read(name) for name in z.namelist()}
        self.parts["xl/styles.xml"] = '<styleSheet><cellXfs><xf/><xf numFmtId="14"/></cellXfs></styleSheet>'
        self.parts[OTHER] = '<worksheet><row r="1"><c r="A1" t="s"><v>1</v></c></row></worksheet>'

    def build(self, body=BODY, text=TEXT, other="<si><t>excluded</t></si>"):
        parts = dict(self.parts)
        parts[DATA] = ('<worksheet xmlns="urn:test"><sheetData>' + body + '</sheetData></worksheet>')
        # Declared counts are untrusted. All limits must use the actual parts.
        if text is not None:
            parts[SST] = f'<sst count="1" uniqueCount="1">{text}{other}</sst>'
        with ZipFile(self.path, "w", ZIP_DEFLATED) as z:
            for name, data in parts.items():
                z.writestr(name, data)

    def rows(self, **options):
        return [row for _, _, source in reader.tables(self.path, [0], lambda *_: None, **options)
                for row in source]

    def verified_read(self, passes):
        opened = []
        original = ZipFile.open

        def track(archive, name, *args, **kwargs):
            opened.append(name)
            return original(archive, name, *args, **kwargs)

        with patch.object(ZipFile, "open", track):
            rows = self.rows(preserve=True)
        self.assertEqual(opened.count(DATA), passes)
        self.assertNotIn(OTHER, opened)
        self.assertEqual(rows, [(9, [" A商品 ", "46027", "5", "FALSE"], {2})])
        self.assertIsInstance(rows[0][1][1], reader.ExcelDate)
        with self.assertRaisesRegex(reader.Stop, "boolean"):
            self.rows(reject_booleans=True)

    def test_small_dictionary_reads_only_selected_sheet_once(self):
        self.build()
        self.verified_read(1)
        with ZipFile(self.path) as z:
            self.assertEqual(reader.dictionary(z, [DATA]), {0: " A商品 "})
        self.build(text="<si><t>replacement</t></si>")
        self.assertEqual(self.rows()[0][1][0], "replacement")

    def test_oversized_table_or_too_many_entries_use_selective_fallback(self):
        self.build()
        for limit in ("_SMALL_SST_BYTES", "_SMALL_SST_ITEMS"):
            with self.subTest(limit=limit), patch.object(reader, limit, 1):
                self.verified_read(2)

    def test_unselected_long_value_cannot_block_or_replace_selected_cell(self):
        long_item = "<si><t>" + "x" * (reader.MAX_CELL + 1) + "</t></si>"
        self.build(other=long_item)
        self.verified_read(2)
        self.build(text=long_item)
        with self.assertRaisesRegex(reader.Stop, "limit"):
            self.rows()

    def test_missing_or_negative_shared_reference_stops(self):
        for index in ("-1", "2"):
            self.build(BODY.replace("<v>0</v>", f"<v>{index}</v>", 1))
            with self.subTest(index=index), self.assertRaisesRegex(reader.Stop, "format"):
                self.rows()

    def test_dtd_and_xml_depth_still_rejected(self):
        for text, reason in (("<!DOCTYPE sst><sst/>", "unsafe"),
                             ("<si>" * 65 + "</si>" * 65, "limit")):
            self.build()
            with ZipFile(self.path) as z:
                parts = {name: z.read(name) for name in z.namelist()}
            parts[SST] = text
            with ZipFile(self.path, "w") as z:
                for k, v in parts.items():
                    z.writestr(k, v)
            with self.subTest(reason=reason), self.assertRaisesRegex(reader.Stop, reason):
                self.rows()

    def test_dense_and_sparse_cells_verify_both_coordinate_components(self):
        self.build('<row r="9"><c r="A9"/><c r="C9"/><c r="BL9"><v>7</v></c></row>', None)
        self.assertEqual(self.rows(), [(9, [""]*63 + ["7"], set())])
        for ref, reason in (("A9", "limit"), ("B8", "format"), ("BM9", "limit"),
                            ("B9x", "format"), ("b9", "format")):
            self.build(f'<row r="9"><c r="A9"/><c r="{ref}"/></row>', None)
            with self.subTest(ref=ref), self.assertRaisesRegex(reader.Stop, reason):
                self.rows()

    def test_discovery_preview_and_exports_match_across_both_string_paths(self):
        from hashlib import sha256

        from backend.local_tables.discovery import discover
        from backend.local_tables.preview import build_page

        self.build('<row r="1"><c r="A1" t="str"><v>Date</v></c>'
                   '<c r="B1" t="str"><v>Item</v></c><c r="C1" t="str"><v>Revenue</v></c></row>'
                   '<row r="2"><c r="A2"><v>46027</v></c><c r="B2" t="s"><v>0</v></c>'
                   '<c r="C2"><v>15</v></c></row>')
        source = dict(index=0, encoding="xlsx", header=1, start=2, end=2, rows=1)
        plan = dict(sources=[source], excluded=[])
        options = dict(digest=sha256(self.path.read_bytes()).hexdigest(), until=0, selected=[0], sheet=0)

        def exercise():
            self.assertEqual(discover(self.path, reader.catalog(self.path))[0]["kind"], "recommended")
            raw = build_page(self.path, **options)
            cleaned = build_page(self.path, **options, preparation=plan)
            self.assertEqual(raw["rows"][1], ["46027", " A商品 ", "15"])
            self.assertEqual(cleaned["rows"], [["46027", "A商品", "15"]])
            result = []
            for fmt in ("csv", "tsv", "json", "xlsx"):
                content = build_page(self.path, **options, preparation=plan, export=fmt)
                if fmt == "xlsx":
                    output = self.path.with_name("clean.xlsx")
                    output.write_bytes(content)
                    rows = [r for _, _, records in reader.tables(output, [0], lambda *_: None) for r in records]
                    self.assertEqual(rows[1][1], cleaned["rows"][0])
                else:
                    self.assertIn("A商品".encode(), content)
                    self.assertNotIn(b"ignored", content)
                    self.assertNotIn(b"excluded", content)
                    result.append(content)
            return result

        fast = exercise()
        with patch.object(reader, "_SMALL_SST_BYTES", 1):
            self.assertEqual(exercise(), fast)
