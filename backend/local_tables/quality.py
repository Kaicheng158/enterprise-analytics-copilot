"""Profile selected tables locally. Only aggregate counts leave the worker."""

from collections import Counter
from contextlib import closing
from hashlib import sha256
import json

from .engine import Workbook, fee_order_key, measure_positions, schema, validate_measures
from .import_index import Fingerprints
from .reader import MAX_COLS, MAX_ROWS, Stop, check, tables


def _required(fields):
    """Present columns whose empty values block Analysis.consume or Facets.observe.

    Missing dimensions may have an existing fallback (including anonymous sales).
    Never infer that every recognized column must be populated.
    """
    required = {"date"}
    if "amount" in fields:
        required.add("age")
    if "inbound" in fields and {"origin", "group"} <= fields:
        required.update(("origin", "group", "mode"))
    if "storage" in fields:
        required.update(k for k in fields if k.startswith("expense"))
        if "season" in fields:
            required.update(("season", "group", "util"))
    if "delivery" in fields:
        required.add("prime")
    for identifier in ("dispatch", "stock", "shipment"):
        if identifier in fields:
            required.add(identifier)
            break
    else:
        if "declared" in fields:
            required.add("item")
            return required & fields

    cost = next((k for k in ("delivery", "storage", "inbound") if k in fields), None)
    if cost:
        required.update((cost, "units", "reported_unit_cost", "delay", "turnover", "duration",
                         "score", "ontime", "surcharge", "duty"))
    elif "audience" in fields:
        required.update(("audience", "conversion", "frequency", "basket", "units"))
    elif "list" in fields:
        required.update(("list", "units"))
        # Missing costs gate profitability, not observed demand or revenue.
        required.update(k for k in fields if k.startswith("discount"))
    elif "amount" in fields:
        required.update(("amount", "score", "units"))
        if "units" in fields:
            required.add("price")
    else:
        required.update(("units", "price"))
    return required & fields


def _profile():
    return dict(total=0, blanks=0, trimmed=0, missing=0, missingRows=0,
                duplicates=0, incomplete=0, fields=Counter(),
                idGaps={"client": 0, "order": 0}, duplicateGaps={"client": 0, "order": 0})


_ENCODE = json.JSONEncoder(ensure_ascii=False).encode


def _fingerprint(row):
    # XLSX and CSV can both omit trailing empty cells. No other differences
    # (including unknown columns or original spacing from the reader) are ignored.
    end = len(row)
    while end and not row[end - 1]:
        end -= 1
    return sha256(_ENCODE(row[:end]).encode()).digest()


def _walk(rows, index, options, stats, progress=None, *, profiling=False):
    # Per-sheet, short-lived fingerprints only. Never compare just an order ID,
    # or collapse formula cells whose cached results happen to match.
    with closing(Fingerprints()) as seen, closing(Fingerprints()) as fee_orders:
        yield from _validated(rows, index, options, stats, progress, profiling, seen, fee_orders)


def _validated(rows, index, options, stats, progress, profiling, seen, fee_orders):
    columns = None
    start = stats["total"]
    for n, original, formulas in rows:
        check(len(original) <= MAX_COLS, "limit")
        row = [value.strip() for value in original]
        if original != row:
            stats["trimmed"] += sum(a != b for a, b in zip(original, row))
        if formulas:
            check(all(row[i] for i in formulas), "missing")
        if not any(row):
            stats["blanks"] += 1
            check(stats["total"] + stats["blanks"] <= MAX_ROWS, "limit")
            continue
        if columns is None:
            check(n <= 32, "schema")
            if sum(bool(value) for value in row) >= 2:
                columns, _ = schema(row)
                check(len(columns) >= 2 and not formulas, "schema")
                width = len(row)
                required = _required(set(columns))
                measures = measure_positions(columns, row)
            yield n, row, formulas
            continue

        stats["total"] += 1
        check(stats["total"] + stats["blanks"] <= MAX_ROWS, "limit")
        if progress and stats["total"] % 5000 == 0:
            progress("scan", stats["total"])
        check(not any(row[width:]), "schema")
        # A bad numeric type must not disappear through deduplication or row exclusion.
        validate_measures(measures, index, n, original)
        row.extend([""] * max(0, width - len(row)))
        # Validate order scope before any row exclusion. Neither cleaning nor
        # narrowing to one SKU can allocate a fee that spans multiple lines.
        if profiling and "expense_order" in columns and "order" in columns and not stats.get("orderFeeConflict"):
            order = fee_order_key(row[columns["order"]])
            token = sha256(order.encode()).digest()
            if not order or fee_orders.repeated(token):
                stats["orderFeeConflict"] = True
                fee_orders.close()
        missing = {k for k, i in columns.items() if not row[i]}
        if missing:
            stats["missing"] += len(missing)
            stats["missingRows"] += 1
            stats["fields"].update(missing)
        if missing & required:
            stats["incomplete"] += 1
            if "incomplete" in options:
                continue
        else:
            # Count optional ID gaps in usable rows. Duplicate gaps are a
            # subset, subtracted only when the user excludes extra copies.
            if missing:
                for role in stats["idGaps"]:
                    if role in missing:
                        stats["idGaps"][role] += 1
            if not formulas and (profiling or "duplicates" in options):
                key = _fingerprint(original)
                if seen.repeated(key):
                    stats["duplicates"] += 1
                    for role in stats["duplicateGaps"]:
                        if role in missing:
                            stats["duplicateGaps"][role] += 1
                    if "duplicates" in options:
                        continue
        yield n, row, formulas
    check(columns and stats["total"] > start, "schema")


class CheckedAggregate:
    """Tentative sums only. Nothing is published before the full profile is verified."""

    def __init__(self, confirmed):
        self.book = Workbook()
        self.confirmed = confirmed
        self.error = None

    def add(self, index, encoding, checked, stats):
        if self.book is None:
            return
        source_failed = False

        def eligible():
            nonlocal source_failed
            try:
                for entry in checked:
                    # Stop tentative work as soon as user input is necessary.
                    # A late order conflict requires replay without that fee.
                    if stats.get("orderFeeConflict") or (
                        not self.confirmed and (stats["incomplete"] or stats["duplicates"])
                    ):
                        self.book = None
                        return
                    yield entry
            except Stop:
                source_failed = True
                raise

        try:
            self.book.add(index, encoding, eligible(), prepared=True)
        except Stop as exc:
            if source_failed:
                # A failure from the reader or quality checks must never be
                # downgraded to an engine issue or hidden by a review.
                raise
            self.book = None
            self.error = exc.with_traceback(None)


def scan(path, indexes, progress, *, aggregate=None, options=()):
    """Count all input records before any optional exclusions across selections."""
    stats = _profile()
    for index, encoding, rows in tables(path, indexes, progress, preserve=True):
        before = stats["total"] - stats["incomplete"]
        checked = _walk(rows, index, options, stats, progress, profiling=True)
        if aggregate is not None:
            aggregate.add(index, encoding, checked, stats)
        # A review, fee conflict or deferred analysis error can stop aggregation
        # early. Finish validation even then, including every excluded row.
        for _ in checked:
            pass
        if stats["total"] - stats["incomplete"] == before:
            stats.setdefault("unusable", []).append(index + 1)
    stats["fields"] = dict(sorted(stats["fields"].items()))
    return stats


def filtered(rows, index, options):
    """Replay a scanned sheet, retaining source row numbers for provenance."""
    options = set(options)
    check(options <= {"incomplete", "duplicates"}, "selection")
    yield from _walk(rows, index, options, _profile())
