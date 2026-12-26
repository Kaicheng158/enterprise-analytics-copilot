"""Synthetic OOXML exercises with no user files or services."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from xml.sax.saxutils import quoteattr
from zipfile import ZipFile

from backend.local_tables import reader
from scripts.verify_table_brief import workbook


class ExcelStyles(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "typed.xlsx"
        workbook(self.path, [[["placeholder"]]])
        with ZipFile(self.path) as archive:
            self.parts = {name: archive.read(name) for name in archive.namelist()}

    def rows(self, body, styles=None, *, rel=None, preserve=False):
        parts = dict(self.parts)
        parts["xl/worksheets/t1.xml"] = f"<worksheet>{body}</worksheet>"
        if styles:
            parts["xl/" + (rel or "styles.xml")] = f"<styleSheet>{styles}</styleSheet>"
            if rel:
                key = "xl/_rels/workbook.xml.rels"
                parts[key] = parts[key].decode().replace(
                    "</Relationships>", f'<Relationship Id="styles" Type="office/styles" Target="{rel}"/></Relationships>'
                )
        with ZipFile(self.path, "w") as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
        return [record for _, _, rows in reader.tables(self.path, [0], lambda *_: None, preserve=preserve)
                for record in rows]

    def formats(self, formats):
        definitions, styles, data = [], [], []
        for i, fmt in enumerate(formats):
            if isinstance(fmt, str):
                definitions.append(f'<numFmt numFmtId="{164+i}" formatCode={quoteattr(fmt)}/>')
                fmt = 164+i
            styles.append(f'<xf numFmtId="{fmt}"/>')
            data.append(f'<row r="{9+i}"><c r="G{9+i}" s="{i}"><v>46027</v></c></row>')
        xml = f'<numFmts>{"".join(definitions)}</numFmts><cellXfs>{"".join(styles)}</cellXfs>'
        records = self.rows(f'<sheetData>{"".join(data)}</sheetData>', xml)
        self.assertEqual(records, [(9+i, [""]*6+["46027"], set()) for i in range(len(formats))])
        return [isinstance(row[6], reader.ExcelDate) for _, row, _ in records]

    def test_builtin_and_custom_date_time_formats_preserve_coordinates_and_serial(self):
        cases = [14, 15, 18, 21, 22, 27, 36, 45, 46, 47, 50, 58, 71, 81,
                 "yyyy-mm-dd", 'yyyy"年"m"月"d"日"', "[$-409]mmm d, yyyy", "h:mm AM/PM",
                 "HH:MM:SS", "[h]:mm:ss", "[mm]", "[ss].0", "0;[Red]yyyy-mm-dd",
                 "[$-F800]", "[$-F400]"]
        self.assertEqual(self.formats(cases), [True]*len(cases))

    def test_numbers_literals_currency_and_text_format_sections_are_not_dates(self):
        cases = [0, 1, 4, 9, 11, 37, 44, 48, 49, "General", "0.00E+00", '0.00" days"',
                 r'0\m', r'0_h', '0.00*m', '[$USD-409]#,##0.00;[Red](#,##0.00);"-";@',
                 '[>=100]0;[Red]0;0;"yyyy-mm-dd"@']
        self.assertEqual(self.formats(cases), [False]*len(cases))

    def test_explicit_date_cached_formula_and_style_only_blank(self):
        xml = ('<sheetData><row r="9"><c r="A9" t="d"><v>2026-01-05</v></c>'
               '<c r="B9" t="n" s="1"><f>TODAY()</f><v> 46027 </v></c>'
               '<c r="C9" s="1"/><c r="D9"><v>0</v></c><c r="E9" s="1" t="b"><v>0</v></c>'
               '<c r="F9" s="1" t="inlineStr"><is><t>46027</t></is></c></row></sheetData>')
        styles = '<cellXfs><xf/><xf numFmtId="14"/></cellXfs>'
        for preserve in (False, True):
            number, values, refs = self.rows(xml, styles, preserve=preserve)[0]
            self.assertEqual((number, refs), (9, {1}))
            self.assertEqual(values, ["2026-01-05", " 46027 " if preserve else "46027", "", "0", "FALSE", "46027"])
            self.assertEqual([isinstance(v.strip(), reader.ExcelDate) for v in values],
                             [True, True, False, False, False, False])

    def test_default_and_inherited_formats_and_explicit_numeric_override(self):
        xml = ('<cols><col min="1" max="2" style="1"/></cols><sheetData>'
               '<row r="9"><c r="A9"><v>46027</v></c><c r="B9" s="0"><v>46027</v></c></row>'
               '<row r="10" customFormat="1" s="1"><c r="C10"><v>0</v></c></row></sheetData>')
        styles = ('<cellStyleXfs><xf/><xf numFmtId="14"/></cellStyleXfs>'
                  '<cellXfs><xf/><xf xfId="1"/></cellXfs>')
        records = self.rows(xml, styles, rel="formats/styles.xml")
        self.assertIsInstance(records[0][1][0], reader.ExcelDate)
        self.assertNotIsInstance(records[0][1][1], reader.ExcelDate)
        self.assertIsInstance(records[1][1][2], reader.ExcelDate)

    def test_invalid_style_references_and_oversized_codes_stop(self):
        data = '<sheetData><row r="9"><c r="G9" s="1"><v>46027</v></c></row></sheetData>'
        for styles in (None, '<cellXfs><xf/></cellXfs>', '<cellXfs><xf/><xf numFmtId="168"/></cellXfs>',
                       '<numFmts><numFmt numFmtId="168" formatCode="' + 'x'*(reader.MAX_CELL+1)
                       + '"/></numFmts><cellXfs><xf/><xf numFmtId="168"/></cellXfs>'):
            with self.subTest(style=(styles or "")[:40]), self.assertRaises(reader.Stop):
                self.rows(data, styles)

    def test_csv_has_no_excel_style_metadata(self):
        path = self.root / "plain.csv"
        path.write_text("Date,Cost\n2026-01-05,46027\n")
        rows = [record for _, _, rows in reader.tables(path, [0], lambda *_: None) for record in rows]
        self.assertEqual(rows[1][1], ["2026-01-05", "46027"])
        self.assertIs(type(rows[1][1][1]), str)
