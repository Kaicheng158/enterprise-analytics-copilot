"""Replay only the imported sheets and the row decisions attached to a ready result."""

from io import BytesIO
from itertools import islice

from .clean_export import MAX_EXPORT_BYTES, write_export
from .quality import filtered
from .reader import MAX_ROWS, check, tables

# A CSV may grow after encoding, quoting and padding. Keep the complete download
# bounded in the worker until integrity and authorization have been rechecked.
class _Output(BytesIO):
    def write(self, data):
        check(self.tell() + len(data) <= MAX_EXPORT_BYTES, "export_size")
        return super().write(data)


def _verified_rows(rows, source, width):
    total, start, end = source["rows"], source["start"], source["end"]
    check(all(type(v) is int for v in (total, source["header"], start, end))
          and 0 < source["header"] < start <= end <= MAX_ROWS + 64
          and 0 < total <= min(MAX_ROWS, end - start + 1)
          and (total == 1) == (start == end), "changed")
    count = 0
    last = None
    for number, row, formulas in rows:
        check(number == start if count == 0 else number > last, "changed")
        count += 1
        # Even a prefix must leave room for every remaining source row.
        check(count <= total and number + total - count <= end, "changed")
        last = number
        # A source can have explicit empty cells after its last header.
        check(len(row) >= width and not any(row[width:]), "changed")
        yield number, row[:width], formulas
    check(count == total and last == end, "changed")


def _sheets(path, catalog, selected, preparation, indexes):
    sources = {s["index"]: s for s in preparation["sources"]}
    check(list(sources) == selected and len(sources) == len(preparation["sources"]), "changed")
    check(all(i in sources for i in indexes), "selection")
    for index, encoding, records in tables(path, indexes, lambda *_: None, preserve=True):
        source = sources[index]
        check(source["encoding"] == encoding, "changed")
        rows = filtered(records, index, preparation["excluded"])
        # Use the engine's recorded header row. A preamble can include a title.
        for number, header, _ in rows:
            if number >= source["header"]:
                check(number == source["header"], "changed")
                break
        else:
            check(False, "changed")
        yield catalog[index][0], header, _verified_rows(rows, source, len(header))


def cleaned_output(path, catalog, selected, preparation, sheet, offset, limit, column, export):
    # None means all imported sheets only for an explicit multi-sheet format.
    if sheet is None:
        check(export in ("xlsx", "json", "csv.zip", "tsv.zip"), "selection")
        indexes = selected
    else:
        check(export in (None, "xlsx", "json", "csv", "tsv"), "selection")
        indexes = [sheet]
    sheets = _sheets(path, catalog, selected, preparation, indexes)
    if export:
        with _Output() as stream:
            write_export(stream, export, sheets)
            return stream.getvalue()

    _, header, records = next(sheets)
    check(0 <= column < len(header), "selection")
    # The server supplies sources from the checksummed report, bound to the
    # input digest and rechecked after preview. Reapply all exclusions from
    # the beginning, but only replay the tail for last pages and exports.
    total = preparation["sources"][selected.index(sheet)]["rows"]
    check(type(total) is int and 0 < total <= MAX_ROWS, "changed")
    check(offset < total, "selection")
    if offset + limit < total:
        records = islice(records, offset + limit)
    grid, numbers, formulas = [], [], []
    for position, (number, row, cached) in enumerate(records, 1):
        if offset < position <= offset + limit:
            grid.append(row[column:])
            numbers.append(number)
            formulas.extend([position - 1, col] for col in sorted(cached) if col >= column)
    check(len(grid) == min(limit, total - offset), "changed")
    return dict(total_rows=total, total_columns=len(header), rows=grid, formulas=formulas,
                headers=header[column:], source_rows=numbers, view="cleaned")
