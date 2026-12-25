"""Replay only the imported sheets and the row decisions attached to a ready result."""

from io import BytesIO

from .clean_export import MAX_EXPORT_BYTES, write_export
from .quality import filtered
from .reader import check, tables

# A CSV may grow after encoding, quoting and padding. Keep the complete download
# bounded in the worker until integrity and authorization have been rechecked.
class _Output(BytesIO):
    def write(self, data):
        check(self.tell() + len(data) <= MAX_EXPORT_BYTES, "export_size")
        return super().write(data)


def _verified_rows(rows, source, width):
    count = 0
    last = None
    for number, row, formulas in rows:
        if count == 0:
            check(number == source["start"], "changed")
        count += 1
        last = number
        # A source can have explicit empty cells after its last header.
        check(len(row) >= width and not any(row[width:]), "changed")
        yield number, row[:width], formulas
    check(count == source["rows"] and last == source["end"], "changed")


def _sheets(path, catalog, selected, preparation, indexes):
    sources = {s["index"]: s for s in preparation["sources"]}
    check(list(sources) == selected, "changed")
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
    grid, numbers, formulas = [], [], []
    total = 0
    for total, (number, row, cached) in enumerate(records, 1):
        if offset < total <= offset + limit:
            grid.append(row[column:])
            numbers.append(number)
            formulas.extend([total - 1, col] for col in sorted(cached) if col >= column)
    check(offset < total, "selection")
    return dict(total_rows=total, total_columns=len(header), rows=grid, formulas=formulas,
                headers=header[column:], source_rows=numbers, view="cleaned")
