"""Local, bounded worksheet suggestions. Full validation belongs to the import worker."""

import csv
from collections import Counter
from io import BytesIO, StringIO
from itertools import islice
import re
import unicodedata
from xml.parsers.expat import ExpatError
from zipfile import BadZipFile, ZipFile
from zlib import error as DeflateError

from .engine import day, number, schema, table_family
from .reader import MAX_CELL, MAX_COLS, MAX_SHEETS, Stop, cells, check, events, records

# At most the first 32 potential header rows + four data rows. These caps apply
# even to sheets with no readable rows and to sparse shared-string indexes.
_PREFIX = 192 * 1024
_ROWS = 36
_STRINGS = 8 * 1024**2
_UNREADABLE = (Stop, BadZipFile, DeflateError, ExpatError, OSError, EOFError, csv.Error,
               KeyError, IndexError, ValueError, OverflowError, UnboundLocalError)
_REFERENCE = re.compile(
    r"(?<![a-z])(?:instructions?|read[\s_-]*me|notes?|answers?|solutions?|summary|summaries|"
    r"dashboards?|reports?|charts?|pivots?|analysis|analyses|overview|results?|guides?|"
    r"metadata|contents?|glossary|dictionary|trends?|questions?|tasks?)(?![a-z])"
    r"|说明|须知|指南|答案|解答|汇总|摘要|概览|分析|看板|透视|图表|报表|结果|目录|字典|趋势|题目|要求"
)


_TOTAL = re.compile(r"(?:(?:grand\s*|sub\s*)?total|合计|小计|总计)", re.I)


def _reference(name):
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", unicodedata.normalize("NFKC", name))
    return bool(_REFERENCE.search(text.casefold()))


class _Preview:
    """Expose only a prefix of each XML part to the original, non-evaluating reader."""

    def __init__(self, archive):
        self.archive = archive

    def open(self, name):
        limit = _STRINGS if name == "xl/sharedStrings.xml" else _PREFIX
        with self.archive.open(name) as stream:
            return BytesIO(stream.read(limit))


def _strings(preview, sheets):
    # Collect only references in the preview, never scan entire worksheets.
    needed = set()
    for _, name in sheets:
        try:
            for _, row in islice(cells(preview, name), _ROWS):
                needed.update(int(c[1]) for c in row if c and c[0] == "s")
        except _UNREADABLE:
            continue
    found = {}
    if not needed:
        return found
    try:
        index, take = -1, False
        for op, tag, data in events(preview, "xl/sharedStrings.xml"):
            if op == 1 and tag == "si":
                index += 1
                value = ""
            elif tag == "t":
                take = op == 1 and index in needed
            elif op == 2 and take:
                value += data
                check(len(value) <= MAX_CELL, "limit")
            elif op == 0 and tag == "si" and index in needed:
                found[index] = value
                if len(found) == len(needed):
                    break
    except _UNREADABLE:
        # A reference outside the prefix only prevents its own sheet being suggested.
        pass
    return found


# Required fields and at least one dimension for each supported grain.
_SHAPES = {
    "delivery": ({"delivery"}, {"carrier", "date", "prime"}),
    "storage": ({"storage"}, {"group", "date", "season"}),
    "inbound": ({"inbound"}, {"mode", "date"}),
    "list": ({"units", "list", "item", "date"}, {"item"}),
    "amount": ({"amount"}, {"date", "item", "group", "segment", "category", "age"}),
    "audience": ({"date", "item", "units", "audience", "conversion", "frequency", "basket"}, {"item"}),
    "declared": ({"declared", "item"}, {"item"}),
    "lines": ({"date", "units", "price"}, {"date"}),
}


def _candidate(name, rows):
    fallback = dict(kind="reference" if _reference(name) else "unknown",
                    family="unknown", fields=[], header=0)
    if fallback["kind"] == "reference":
        return fallback, "¤"
    try:
        result, unit = fallback, "¤"
        for n, row, formulas in islice(rows, _ROWS):
            check(len(row) <= MAX_COLS)
            values = [v.strip() for v in row]
            if not any(values):
                continue
            if not result["header"]:
                check(n <= 32)
                if sum(map(bool, values)) < 2:
                    if _reference("".join(values)):
                        return dict(fallback, kind="reference"), "¤"
                    continue
                columns, unit = schema(values)
                check(len(columns) >= 2 and not formulas)
                keys = columns.keys()
                family = table_family(keys)
                required, dimensions = _SHAPES[family]
                check(required <= keys and dimensions & keys)
                # Keyed logistics rows require the corresponding relationship to be complete.
                if "dispatch" in keys:
                    check({"stock", "delivery"} <= keys)
                elif "stock" in keys:
                    check({"shipment", "storage"} <= keys)
                elif "shipment" in keys:
                    check({"mode", "inbound"} <= keys)
                width = len(values)
                result = dict(kind="ambiguous", family=family, fields=list(keys), header=n)
                continue
            check(not any(values[width:]))
            if formulas.intersection(columns.values()):
                return dict(result, kind="ambiguous"), unit
            values += [""] * max(0, width - len(values))
            fields = {role: values[i] for role, i in columns.items()}
            if any(_TOTAL.fullmatch(fields[k]) for k in keys & {"item", "group", "category", "segment", "date"}):
                return dict(result, kind="ambiguous"), unit
            if any(fields[k] for k in dimensions & keys) and all(fields[k] for k in required):
                if fields.get("date"):
                    day(fields["date"])
                for k in required - {"date", "item"}:
                    number(fields[k])
                result["kind"] = "recommended"
            if n >= result["header"] + 4:
                break
        return result, unit
    except _UNREADABLE:
        # Even a dirty sample can overlap another sheet with the same recognized grain.
        return (dict(result, kind="ambiguous"), unit) if result["header"] else (fallback, "¤")


def _csv_rows(path):
    with path.open("rb") as stream:
        data = stream.read(_PREFIX)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    for n, row in enumerate(csv.reader(StringIO(text, newline=""), strict=True), 1):
        check(all(len(v) <= MAX_CELL for v in row))
        yield n, row, set()


def discover(path, sheets):
    """Take reader.catalog output. Never expose cell content or select by name alone."""
    if path.suffix == ".csv":
        candidates = [_candidate("CSV", _csv_rows(path))]
    else:
        with ZipFile(path) as z:
            preview = _Preview(z)
            strings = _strings(preview, sheets) if "xl/sharedStrings.xml" in z.namelist() else {}
            candidates = [_candidate(title, records(preview, part, strings)) for title, part in sheets]

    counts = Counter(c["family"] for c, _ in candidates if c["family"] != "unknown")
    currencies = {unit for c, unit in candidates if c["kind"] == "recommended" and unit != "¤"}
    # Multiple grains of the same sales may overlap. Distinct logistics tables
    # and complementary price/quantity tables can still be recommended together.
    sales = {"amount", "lines", "list"} & counts.keys()
    for c, _ in candidates:
        family = c["family"]
        if c["kind"] == "recommended" and (
            counts[family] > 1 or sum(counts.values()) > MAX_SHEETS or len(currencies) > 1
            or (family in sales and len(sales) > 1)
            or (family == "declared" and counts["inbound"] != 1)
        ):
            c["kind"] = "ambiguous"
    return [c for c, _ in candidates]
