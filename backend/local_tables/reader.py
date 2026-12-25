"""Bounded, non-evaluating CSV and OOXML reader for the isolated local workspace."""

import csv
import posixpath
import re
from pathlib import Path
from xml.parsers import expat
from zipfile import ZipFile

MAX_BYTES = 64 * 1024**2
MAX_ROWS = 750_000
MAX_COLS = 64
MAX_SHEETS = 8
MAX_CELL = 4096


class Stop(Exception):
    """Closed internal error code, never a source value."""


def check(condition, code="format"):
    if not condition:
        raise Stop(code)


def events(z, name):
    parser = expat.ParserCreate(namespace_separator="|")
    queue = []
    depth = 0

    # Excel stores pronunciation guides in rPh/t next to the real runs.
    # Ignore only their text so discovery, preview, analysis and exports
    # agree for both inline and shared strings. Keep all structural checks.
    phonetic = False

    def start(tag, attrs):
        nonlocal depth, phonetic
        depth += 1
        check(depth <= 64 and len(attrs) <= 64, "limit")
        tag = tag.rsplit("|", 1)[-1]
        if phonetic:
            check(tag == "t")
        if tag == "rPh":
            phonetic = True
        queue.append((1, tag, {k.rsplit("|", 1)[-1]: v for k, v in attrs.items()}))

    def end(tag):
        nonlocal depth, phonetic
        depth -= 1
        tag = tag.rsplit("|", 1)[-1]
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


def cells(z, name):
    row = None
    cell = part = False
    last = 0
    for op, tag, a in events(z, name):
        if op == 2:
            if part:
                value += a
                check(len(value) <= MAX_CELL, "limit")
        elif op == 1:
            if tag == "row":
                check(row is None)
                number = int(a["r"])
                check(number > last and number <= MAX_ROWS + 64, "limit")
                row = []
                last = number
            elif tag == "c":
                check(row is not None and not cell)
                ref = re.fullmatch(r"([A-Z]{1,3})(\d+)", a["r"])
                check(ref and int(ref[2]) == number)
                pos = 0
                for ch in ref[1]:
                    pos = pos * 26 + ord(ch) - 64
                check(len(row) < pos <= MAX_COLS, "limit")
                row.extend([None] * (pos - len(row) - 1))
                kind, value, formula, cell = a.get("t", "n"), "", False, True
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
    out = {}
    index, take = -1, False
    for op, tag, a in events(z, "xl/sharedStrings.xml"):
        if op == 1 and tag == "si":
            index += 1
            value = ""
        elif tag == "t":
            take = op == 1 and index in needed
        elif op == 2 and take:
            value += a
            check(len(value) <= MAX_CELL, "limit")
        elif op == 0 and tag == "si" and index in needed:
            out[index] = value
    check(len(needed) == len(out))
    return out


def records(z, sheet, strings, *, preserve=False, reject_booleans=False):
    for number, row in cells(z, sheet):
        data, cached = [], set()
        for i, item in enumerate(row):
            if not item:
                data.append("")
                continue
            kind, v, formula = item
            check(kind != "e", "missing")
            # OOXML booleans store FALSE/TRUE as 0/1. Reject before discarding the type.
            if reject_booleans:
                check(kind != "b", "boolean")
            # Compare literals before trimming in the opt-in quality pass.
            data.append(strings[int(v)] if kind == "s" else (v if preserve else v.strip()))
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
        strings = dictionary(z, [sheets[i][1] for i in indexes])
        for i in indexes:
            yield i, "xlsx", records(z, sheets[i][1], strings, preserve=preserve,
                                     reject_booleans=reject_booleans)
