"""Write prepared rows once, with no source workbook objects or executable cells."""

import csv
import json
import re
from html import escape
from itertools import chain, islice
from zipfile import ZIP_DEFLATED, ZipFile

from .engine import numeric_columns, schema
from .reader import MAX_COLS, MAX_ROWS, MAX_SHEETS, XLSX_ROWS, Stop, check

EXPORT_TYPES = {
    "csv": "text/csv",
    "tsv": "text/tab-separated-values",
    "csv.zip": "application/zip",
    "tsv.zip": "application/zip",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "json": "application/json",
}
MAX_EXPORT_BYTES = 128 * 1024**2

_NS = "http://schemas.openxmlformats.org/"
_MAIN = _NS + "spreadsheetml/2006/main"
_REL = _NS + "officeDocument/2006/relationships"
_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml."
_PREFIX = re.compile(r"^[\s\x00-\x1f\ufeff]*[=+\-@＝＋－＠]|^[\t\r\n]")
_DECIMAL = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_MEASURE = re.compile(r"-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,20})?|-?\.[0-9]{1,20}")
_LITERAL_ESCAPE = re.compile(r"_(?=[xX][0-9a-fA-F]{4}_)")
_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_LETTERS = tuple(
    (chr(64 + i // 26) if i >= 26 else "") + chr(65 + i % 26) for i in range(MAX_COLS)
)


def _csv_cell(value):
    # Same policy as Studio's report CSV, including formula-like column names.
    if _PREFIX.match(value) and not _DECIMAL.fullmatch(value):
        return "'" + value
    return value


def _text(value):
    # SpreadsheetML escapes XML-forbidden control characters, so a literal
    # sequence like "_x0001_" needs its leading underscore protected first.
    value = _LITERAL_ESCAPE.sub("_x005F_", value)
    value = _INVALID_XML.sub(lambda m: f"_x{ord(m[0]):04X}_", value)
    return escape(value, quote=False).replace("\r", "&#13;")


def _name(raw, used):
    # Excel limits sheet names to 31 UTF-16 units, including any conflict suffix.
    base = re.sub(r"[\x00-\x1f\ufffe\uffff\\/*?:\[\]]", "_", raw).strip(" '") or "Sheet"
    suffix = ""
    for number in range(1, MAX_SHEETS + 2):
        prefix = base.encode("utf-16-le")[:2 * (31 - len(suffix))].decode("utf-16-le", "ignore")
        name = prefix.rstrip(" '") + suffix
        if name.casefold() not in used:
            used.add(name.casefold())
            return _LITERAL_ESCAPE.sub("_x005F_", name)
        suffix = f" ({number + 1})"
    raise Stop("selection")


def _rows(header, rows):
    width = len(header)
    check(1 <= width <= MAX_COLS, "limit")
    yield header
    for n, (_, values, _) in enumerate(rows, 1):
        check(n <= MAX_ROWS, "limit")
        check(len(values) == width, "changed")
        yield values


class _Delimited:
    """Apply the download bound to the combined uncompressed members too."""

    def __init__(self, stream, remaining):
        self.stream = stream
        self.remaining = remaining
        self.write("\ufeff")

    def write(self, text):
        data = text.encode("utf-8")
        self.remaining -= len(data)
        check(self.remaining >= 0, "export_size")
        self.stream.write(data)


def _delimited(stream, fmt, header, rows, remaining=MAX_EXPORT_BYTES):
    output = _Delimited(stream, remaining)
    writer = csv.writer(output, delimiter="\t" if fmt == "tsv" else ",",
                        quoting=csv.QUOTE_ALL, lineterminator="\r\n")
    for row in _rows(header, rows):
        writer.writerow(map(_csv_cell, row))
    return output.remaining


def _archive(stream, fmt, sheets):
    remaining = MAX_EXPORT_BYTES
    count = 0
    with ZipFile(stream, "w", ZIP_DEFLATED, compresslevel=3) as archive:
        for count, (name, header, rows) in enumerate(sheets, 1):
            check(count <= MAX_SHEETS, "selection")
            # No source paths, extensions or control characters. The ordinal is
            # unique even for colliding names, reserved words and case folding.
            label = re.sub(r"[^\w -]+", "_", name)[:48].strip(" _-") or "Sheet"
            with archive.open(f"{count:02}-{label}.{fmt}", "w") as member:
                remaining = _delimited(member, fmt, header, rows, remaining)
    check(count > 0, "selection")


def _json(stream, sheets):
    # Arrays retain column order and duplicate/blank headings. Keep IDs, large
    # numbers and cached values as strings. Encode one row at a time.
    def encoded(value):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    count = 0
    stream.write(b'{"sheets":[')
    for count, (name, header, rows) in enumerate(sheets, 1):
        check(count <= MAX_SHEETS, "selection")
        if count > 1:
            stream.write(b",")
        values = _rows(header, rows)
        stream.write(b'{"name":' + encoded(name) + b',"headers":' + encoded(next(values)) + b',"rows":[')
        for i, row in enumerate(values):
            if i:
                stream.write(b",")
            stream.write(encoded(row))
        stream.write(b"]}")
    check(count > 0, "selection")
    stream.write(b"]}")


def _numeric_columns(header):
    fields, _ = schema(header)
    return numeric_columns(fields)


def _sheet(target, header, rows, *, numeric=None):
    if numeric is None:
        numeric = _numeric_columns(header)
    target.write((
        f'<worksheet xmlns="{_MAIN}"><sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews><sheetFormatPr defaultColWidth="18" defaultRowHeight="16"/>'
        '<sheetData>'
    ).encode())
    for n, row in enumerate(_rows(header, rows), 1):
        parts = [f'<row r="{n}">']
        for i, value in enumerate(row):
            ref = _LETTERS[i] + str(n)
            if not value and n > 1:
                # Preserve the source width, without writing every blank cell.
                if i == len(row) - 1:
                    parts.append(f'<c r="{ref}"/>')
                continue
            # A spreadsheet may round long numbers. Preserve identifiers,
            # leading zeroes, unrecognized fields and high precision as text.
            if (n > 1 and i in numeric and _MEASURE.fullmatch(value)
                    and len(value.lstrip("-0").replace(".", "").lstrip("0")) <= 15):
                parts.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                style = ' s="1"' if n == 1 else ""
                parts.append(f'<c r="{ref}" t="inlineStr"{style}><is>'
                             f'<t xml:space="preserve">{_text(value)}</t></is></c>')
        parts.append("</row>")
        target.write("".join(parts).encode())
    target.write(f'</sheetData><autoFilter ref="A1:{_LETTERS[len(header)-1]}{n}"/></worksheet>'.encode())


_STYLES = f"""<styleSheet xmlns="{_MAIN}">
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>
<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF203952"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border/></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>"""


def _relationships(parts):
    links = "".join(
        f'<Relationship Id="rId{i}" Type="{_REL}/{kind}" Target="{target}"/>'
        for i, (kind, target) in enumerate(parts, 1)
    )
    return f'<Relationships xmlns="{_NS}package/2006/relationships">{links}</Relationships>'


def _excel_parts(sheets):
    """Split long CSV sources in order. Every sheet repeats the authenticated header."""
    for source, (name, header, rows) in enumerate(sheets):
        iterator = iter(rows)
        yield source, name, header, islice(iterator, min(XLSX_ROWS - 1, MAX_ROWS))
        for part, first in enumerate(iterator, 1):
            # The consumer finishes each lazy part before requesting the next.
            preceding = part * (XLSX_ROWS - 1)
            check(preceding < MAX_ROWS, "limit")
            size = min(XLSX_ROWS - 1, MAX_ROWS - preceding)
            yield source, name, header, chain((first,), islice(iterator, size - 1))


def _xlsx(stream, sheets, *, numeric_by_sheet=None):
    from xml.sax.saxutils import quoteattr

    with ZipFile(stream, "w", ZIP_DEFLATED, compresslevel=3) as archive:
        entries, links, used = [], [], {"history"}
        for i, (source, name, header, rows) in enumerate(_excel_parts(sheets), 1):
            check(i <= MAX_SHEETS, "selection")
            path = f"worksheets/sheet{i}.xml"
            title = quoteattr(_name(name, used))
            entries.append(f'<sheet name={title} sheetId="{i}" r:id="rId{i}"/>')
            links.append(("worksheet", path))
            with archive.open("xl/" + path, "w") as target:
                _sheet(target, header, rows, numeric=numeric_by_sheet[source] if numeric_by_sheet else None)
        check(entries, "selection")
        links.append(("styles", "styles.xml"))
        archive.writestr("xl/styles.xml", _STYLES)
        archive.writestr("_rels/.rels", _relationships([("officeDocument", "xl/workbook.xml")]))
        archive.writestr("xl/_rels/workbook.xml.rels", _relationships(links))
        archive.writestr("xl/workbook.xml", (
            f'<workbook xmlns="{_MAIN}" xmlns:r="{_REL}"><bookViews><workbookView/></bookViews>'
            f'<sheets>{"".join(entries)}</sheets></workbook>'
        ))
        types = "".join(
            f'<Override PartName="/xl/{path}" ContentType="{_MIME}{kind}+xml"/>'
            for kind, path in links + [("sheet.main", "workbook.xml")]
        )
        archive.writestr("[Content_Types].xml", (
            f'<Types xmlns="{_NS}package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Default Extension="xml" ContentType="application/xml"/>{types}</Types>'
        ))


def write_export(stream, fmt, sheets):
    """Consume each selected sheet before advancing the isolated reader.

    The caller owns the output stream and must discard partial bytes on failure.
    """
    check(fmt in EXPORT_TYPES, "selection")
    try:
        if fmt == "xlsx":
            _xlsx(stream, sheets)
        elif fmt == "json":
            _json(stream, sheets)
        elif fmt.endswith(".zip"):
            _archive(stream, fmt.removesuffix(".zip"), sheets)
        else:
            count = 0
            for count, (_, header, rows) in enumerate(sheets, 1):
                check(count == 1, "selection")
                _delimited(stream, fmt, header, rows)
            check(count == 1, "selection")
    except (UnicodeError, csv.Error):
        raise Stop("format") from None
