"""Bounded, non-evaluating CSV and OOXML reader for the isolated local workspace."""

import csv
import posixpath
import re
from pathlib import Path
from xml.parsers import expat
from zipfile import ZipFile

MAX_BYTES = 128 * 1024**2
MAX_ROWS = 3_000_000
XLSX_ROWS = 1_048_576  # Includes the header, regardless of the CSV row budget.
MAX_COLS = 64
MAX_SHEETS = 8
MAX_CELL = 4096
WORK_ROWS = 750_000


def work_units(rows):
    """One original time allowance per 750k verified rows, never user estimates."""
    if type(rows) is not int or not 0 < rows <= MAX_ROWS:
        return 1
    return 1 + (rows - 1) // WORK_ROWS

# Cap *both* the actual XML bytes and number of entries, independent of
# workbook-supplied counts. Larger parts use the selective index pass.
_SMALL_SST_BYTES = 8 * 1024**2
_SMALL_SST_ITEMS = 131_072
_CELL_REF = re.compile(r"([A-Z]{1,3})(\d+)")
_PLAIN_ATTRS = frozenset(("r", "s", "t", "spans", "ht", "customHeight", "customFormat"))


class Stop(Exception):
    """Closed internal error code, never a source value."""


def check(condition, code="format"):
    if not condition:
        raise Stop(code)


def events(z, name):
    parser = expat.ParserCreate(namespace_separator="|")
    queue = []
    depth = 0
    local_names = {}

    def local(tag):
        # XML element names are highly repetitive. Keep this tiny cache
        # local to one part and bounded even for unusual namespaces.
        short = local_names.get(tag)
        if short is None:
            short = tag.rsplit("|", 1)[-1]
            if len(local_names) < 64 and len(tag) <= 512:
                local_names[tag] = short
        return short

    # Excel stores pronunciation guides in rPh/t next to the real runs.
    # Ignore only their text so discovery, preview, analysis and exports
    # agree for both inline and shared strings. Keep all structural checks.
    phonetic = False

    def start(tag, attrs):
        nonlocal depth, phonetic
        depth += 1
        check(depth <= 64 and len(attrs) <= 64, "limit")
        tag = local(tag)
        if phonetic:
            check(tag == "t")
        if tag == "rPh":
            phonetic = True
        if attrs and not attrs.keys() <= _PLAIN_ATTRS:
            attrs = {k.rsplit("|", 1)[-1]: v for k, v in attrs.items()}
        queue.append((1, tag, attrs))

    def end(tag):
        nonlocal depth, phonetic
        depth -= 1
        tag = local(tag)
        if tag == "rPh":
            phonetic = False
        queue.append((0, tag, None))

    def characters(text):
        if not phonetic:
            queue.append((2, "", text))

    def prohibited(*_):
        raise Stop("unsafe")

    parser.StartDoctypeDeclHandler = parser.ExternalEntityRefHandler = prohibited
    parser.EntityDeclHandler = prohibited
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = characters
    with z.open(name) as stream:
        while True:
            data = stream.read(65536)
            parser.Parse(data, not data)
            yield from queue
            queue.clear()
            if not data:
                break


def catalog(path):
    check(0 < path.stat().st_size <= MAX_BYTES, "limit")
    if path.suffix == ".csv":
        return [("CSV", None)]
    check(path.suffix == ".xlsx")
    with ZipFile(path) as z:
        items = z.infolist()
        check(0 < len(items) <= 2048 and sum(i.file_size for i in items) <= 512 * 1024**2, "limit")
        names = set()
        for item in items:
            name = item.filename
            check(
                name not in names
                and not name.startswith("/")
                and ".." not in name.split("/")
                and "\\" not in name
                and item.compress_type in (0, 8)
                and not item.flag_bits & 1,
                "unsafe",
            )
            check(
                not re.search(
                    r"vbaproject|externallinks/|macrosheets/|activex/|embeddings/|connections\.xml",
                    name,
                    re.I,
                ),
                "unsafe",
            )
            names.add(name)
        rels = {}
        for name in names:
            if not (name.endswith(".rels") or name == "[Content_Types].xml"):
                continue
            check(z.getinfo(name).file_size <= 1024**2, "limit")
            for op, tag, a in events(z, name):
                if op != 1:
                    continue
                check("macro" not in a.get("ContentType", "").lower(), "unsafe")
                if tag == "Relationship":
                    dest = a["Target"]
                    check(a.get("TargetMode", "Internal") == "Internal" and ":" not in dest, "unsafe")
                    if name == "xl/_rels/workbook.xml.rels" and a["Type"].endswith("/worksheet"):
                        target = posixpath.normpath(posixpath.join("xl", dest)).lstrip("/")
                        check(
                            target in names
                            and target.startswith("xl/worksheets/")
                            and a["Id"] not in rels
                        )
                        rels[a["Id"]] = target
        found = []
        for op, tag, a in events(z, "xl/workbook.xml"):
            if op != 1:
                continue
            if tag == "workbookPr":
                check(a.get("date1904", "0") in ("0", "false"), "calendar")
            if tag == "sheet" and a.get("state", "visible") == "visible":
                check(len(a["name"]) <= 80 and a["id"] in rels)
                found.append((a["name"], rels[a["id"]]))
        check(0 < len(found) <= 64 and len(set(x[1] for x in found)) == len(found))
        return found


class ExcelDate(str):
    """A date/time cell's original text, not a converted timestamp or a measure."""

    __slots__ = ()

    def strip(self, chars=None):
        # Preserve provenance when the optional quality filter trims cells.
        return ExcelDate(super().strip(chars))


# Excel's built-in dates, times and elapsed time codes, including localized
# East Asian and Thai variants. These IDs refer to number formats, not cell XFs.
_DATE_FORMATS = frozenset((*range(14, 23), *range(27, 37), *range(45, 48),
                           *range(50, 59), *range(71, 82)))
_FORMAT_TOKENS = re.compile(r'"[^"]*"|[\\_*].|\[[^\]]*\]|general|a/p|e[+-][0#?]+|.', re.I | re.S)


def _temporal(code):
    """Recognise date/time tokens outside literals, padding and locale directives."""
    check(len(code) <= MAX_CELL, "limit")
    section = 0
    for match in _FORMAT_TOKENS.finditer(code):
        token = match[0].lower()
        check(token not in ('"', "["))  # malformed literal or bracket directive
        if token == ";":
            section += 1
            # The fourth section is for text only. Mixed numeric sections are
            # ambiguous for measures; ask the caller to verify them.
            if section == 3:
                break
        elif token in {"y", "m", "d", "h", "s", "g", "e", "a/p", "[h]", "[hh]",
                       "[m]", "[mm]", "[s]", "[ss]", "[$-f800]", "[$-f400]",
                       "[$-x-sysdate]", "[$-x-systime]"}:
            return True
    return False


def _id(value):
    check(1 <= len(value) <= 10 and value.isascii() and value.isdigit())
    return int(value)


def _date_styles(z):
    """Bound styles once per workbook. Resolve cell XF indexes, not serial ranges."""
    targets = []
    for op, tag, attrs in events(z, "xl/_rels/workbook.xml.rels"):
        if op == 1 and tag == "Relationship" and attrs.get("Type", "").endswith("/styles"):
            targets.append(posixpath.normpath(posixpath.join("xl", attrs["Target"])).lstrip("/"))
            check(len(targets) == 1)
    name = targets[0] if targets else "xl/styles.xml"
    if not targets and name not in z.namelist():
        return (False,)
    check(name.startswith("xl/") and name in z.namelist())
    check(z.getinfo(name).file_size <= 16 * 1024**2, "limit")
    custom, bases, xfs, path = {}, [], [], []
    for op, tag, attrs in events(z, name):
        if op == 0:
            path.pop()
        elif op == 1:
            if not path:
                check(tag == "styleSheet")
            elif len(path) == 2 and path[-1] == "numFmts" and tag == "numFmt":
                check(len(custom) < 65536, "limit")
                check("numFmtId" in attrs and "formatCode" in attrs)
                index = _id(attrs["numFmtId"])
                check(index not in custom)
                custom[index] = _temporal(attrs["formatCode"])
            elif len(path) == 2 and tag == "xf" and path[-1] in ("cellStyleXfs", "cellXfs"):
                number = _id(attrs["numFmtId"]) if "numFmtId" in attrs else None
                if path[-1] == "cellStyleXfs":
                    check(len(bases) < 65536, "limit")
                    bases.append(number or 0)
                else:
                    check(len(xfs) < 65536, "limit")
                    xfs.append((number, _id(attrs.get("xfId", "0")),
                                attrs.get("applyNumberFormat") in ("0", "false")))
            path.append(tag)

    def temporal(number):
        check(number < 164 or number in custom)
        return custom.get(number, number in _DATE_FORMATS)

    result = []
    for number, parent, inherit in xfs:
        if number is None or inherit:
            check(parent < len(bases) or parent == 0)
            if bases and temporal(bases[parent]):
                result.append(True)
                continue
        result.append(temporal(number or 0))
    return tuple(result) or (False,)


def cells(z, name, *, date_styles=None):
    row = None
    cell = part = False
    last = 0
    # Only full record reads request typing. Discovery and raw preview operate
    # on prefixes or raw values and do not need to expand additional parts.
    column_styles = {}
    ranges = 0
    for op, tag, a in events(z, name):
        if op == 2:
            if part:
                value += a
                check(len(value) <= MAX_CELL, "limit")
        elif op == 1:
            if tag == "col" and date_styles is not None and "style" in a:
                ranges += 1
                check(ranges <= 16384, "limit")
                low, high = _id(a["min"]), _id(a["max"])
                check(1 <= low <= high <= 16384)
                style = _id(a["style"])
                for index in range(low, min(high, MAX_COLS) + 1):
                    column_styles[index] = style
            elif tag == "row":
                check(row is None)
                row_style = None
                if date_styles is not None and "s" in a and a.get("customFormat") not in ("0", "false"):
                    row_style = _id(a["s"])
                number = int(a["r"])
                check(last < number <= XLSX_ROWS, "limit")
                row = []
                row_digits = str(number)
                last = number
            elif tag == "c":
                check(row is not None and not cell)
                # Dense rows usually carry the exact next coordinate. Comparing
                # the whole reference verifies the column AND the row number.
                pos = len(row) + 1
                check(pos <= MAX_COLS, "limit")
                if pos > 26 or a["r"] != chr(64 + pos) + row_digits:
                    ref = _CELL_REF.fullmatch(a["r"])
                    check(ref and int(ref[2]) == number)
                    pos = 0
                    for ch in ref[1]:
                        pos = pos * 26 + ord(ch) - 64
                    check(len(row) < pos <= MAX_COLS, "limit")
                    row.extend([None] * (pos - len(row) - 1))
                kind, value, formula, cell = a.get("t", "n"), "", False, True
                if date_styles is not None and kind == "n":
                    style = _id(a["s"]) if "s" in a else row_style
                    if style is None:
                        style = column_styles.get(pos, 0)
                    check(style < len(date_styles))
                    if date_styles[style]:
                        kind = "d"
            elif tag in ("v", "t") and cell:
                part = True
            elif tag == "f" and cell:
                formula = True
        elif tag in ("v", "t"):
            part = False
        elif tag == "c":
            check(cell and kind in ("n", "str", "inlineStr", "s", "b", "d", "e"))
            if kind == "b":
                # Keep flags distinct from real numbers in raw and cleaned
                # previews, exports and any downstream numeric validation.
                check(value in ("0", "1", "true", "false", ""))
                if value:
                    value = "TRUE" if value in ("1", "true") else "FALSE"
            row.append((kind, value, formula))
            cell = False
        elif tag == "row":
            yield number, row
            row = None


def _strings_for_records(z, selected):
    # Only the records reader inside the worker sees this per-file cache.
    # Small parts avoid a full pass over selected sheets just to find IDs.
    name = "xl/sharedStrings.xml"
    if name in z.namelist() and z.getinfo(name).file_size <= _SMALL_SST_BYTES:
        strings = shared_strings(z, None)
        if strings is not None:
            return strings
    return dictionary(z, selected)


def dictionary(z, selected):
    # Keep only shared strings referenced by the selected worksheets.
    if "xl/sharedStrings.xml" not in z.namelist():
        return {}
    needed = set()
    for name in selected:
        for _, row in cells(z, name):
            for v in row:
                if v and v[0] == "s":
                    needed.add(int(v[1]))
                    check(len(needed) <= 750_000, "limit")
    return shared_strings(z, needed)


def shared_strings(z, needed):
    # None requests the bounded fast path. If an unused entry is too
    # long, defer its validation to the normal selected-reference pass.
    preload = needed is None
    out = {}
    index, take = -1, False
    for op, tag, a in events(z, "xl/sharedStrings.xml"):
        if op == 1 and tag == "si":
            index += 1
            if preload and index >= _SMALL_SST_ITEMS:
                return None
            value = ""
        elif tag == "t":
            take = op == 1 and index >= 0 and (preload or index in needed)
        elif op == 2 and take:
            value += a
            if preload and len(value) > MAX_CELL:
                return None
            check(len(value) <= MAX_CELL, "limit")
        elif op == 0 and tag == "si" and (preload or index in needed):
            out[index] = value
    check(preload or len(needed) == len(out))
    return out


def records(z, sheet, strings, *, preserve=False, reject_booleans=False, date_styles=None):
    if date_styles is None and isinstance(z, ZipFile):
        date_styles = _date_styles(z)
    for number, row in cells(z, sheet, date_styles=date_styles):
        data, cached = [], set()
        for i, item in enumerate(row):
            if not item:
                data.append("")
                continue
            kind, v, formula = item
            check(kind != "e", "missing")
            # OOXML booleans store FALSE/TRUE as 0/1. Reject before discarding the type.
            # Weekly mapping may opt into strict types for specific source
            # columns. Unrelated checkboxes are never read as measures.
            if reject_booleans is True or (reject_booleans and i in reject_booleans):
                check(kind != "b", "boolean")
            if kind == "d" and v.strip():
                v = ExcelDate(v)
            # Compare literals before trimming in the opt-in quality pass.
            if kind == "s":
                index = int(v)
                check(index in strings)
                data.append(strings[index])
            else:
                data.append(v if preserve else v.strip())
            if formula:
                cached.add(i)
        yield number, data, cached


def tables(path: Path, indexes, progress, *, preserve=False, reject_booleans=False):
    sheets = catalog(path)
    check(
        0 < len(indexes) <= MAX_SHEETS
        and len(set(indexes)) == len(indexes)
        and all(type(i) is int and 0 <= i < len(sheets) for i in indexes),
        "selection",
    )
    if path.suffix == ".csv":
        encoding = "utf-8-sig"
        try:
            with path.open(encoding=encoding) as stream:
                while stream.read(65536):
                    pass
        except UnicodeDecodeError:
            encoding = "latin-1"
        with path.open(encoding=encoding, newline="") as stream:
            csv.field_size_limit(MAX_CELL)
            yield 0, encoding, (
                (i, row, set()) for i, row in enumerate(csv.reader(stream, strict=True), 1)
            )
        return
    with ZipFile(path) as z:
        progress("index", 0)
        date_styles = _date_styles(z)
        strings = _strings_for_records(z, [sheets[i][1] for i in indexes])
        for i in indexes:
            yield i, "xlsx", records(z, sheets[i][1], strings, preserve=preserve,
                                     reject_booleans=reject_booleans, date_styles=date_styles)
