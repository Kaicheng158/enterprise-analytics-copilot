"""Stream a complete snapshot. Limit presentation only, never the population checked."""
import heapq
import sqlite3
from contextlib import closing

from . import operating
from .reader import MAX_ROWS, Stop, check, tables
from .weekly import column_name

SHOW = 60


def _scan(path, opt, mapping, choices, location):
    from .operating_import import BOOL, parse
    strict = {i for role, i in mapping.items() if role not in BOOL}
    count = 0
    for _, enc, records in tables(path, [opt["sheet"]], lambda *_: None,
                                  preserve=True, reject_booleans=strict):
        for number, row, formulas in records:
            if number <= opt["header"] or not any(c.strip() for c in row):
                continue
            count += 1
            check(count <= MAX_ROWS and len(row) <= 64, "limit")
            entry, raw = {"row": number, "id": str(number)}, [number]
            for role, col in mapping.items():
                location[0] = column_name(col) + str(number)
                check(col not in formulas, "formula")
                literal = row[col] if col < len(row) else ""
                check(len(literal) <= 80, "limit")
                raw.append(literal)
                entry[role] = parse(role, literal, enc == "xlsx")
                if role == "currency":
                    check(entry[role] == choices["currency"], "currency")
            location[0] = str(number)
            yield entry, raw
    check(count, "empty")


def evaluate_detail(path, kind, opt, mapping, choices, part):
    """Retain original order for short results and all counts for large ones."""
    from .operating_import import evaluate
    flag, key, money = {"stock": ("stale", "lot", "tied"),
                        "invoices": ("overdue", "invoice", "balance"),
                        "customers": ("late", "id", None)}[kind]
    location = [""]
    first, refs, raw_rows = [], {}, []
    earliest = choices["through"]
    summary = dict(rows=0, groups=0, total=0, missing=False, gapCount=0)

    def stream():
        return _scan(path, opt, mapping, choices, location)

    def population(db):
        nonlocal earliest
        db.execute("create table seen(k text primary key) without rowid")
        if kind == "customers":
            db.execute("create table visits(k text primary key, day text, n integer, visits_count integer) without rowid")
        for entry, raw in stream():
            summary["rows"] += 1
            if key in mapping:
                location[0] = column_name(mapping[key]) + str(entry["row"])
                try:
                    db.execute("insert into seen values(?)", (entry[key],))
                except sqlite3.IntegrityError:
                    raise Stop("duplicate") from None
            location[0] = str(entry["row"])
            if kind != "customers":
                yield evaluate(kind, [entry], choices)[0], raw
                continue
            check(entry["day"] <= choices["through"], "period")
            earliest = min(earliest, entry["day"])
            customer = entry["customer"]
            if summary["rows"] <= SHOW:
                refs.setdefault(customer, []).append(entry["row"])
                raw_rows.append(raw)
            # Only the latest valid purchase matters. A customer with no valid
            # purchase remains unknown, never lost. Keep a traceable source row.
            db.execute("""insert into visits values(?,?,?,1) on conflict(k) do update
                          set visits_count=visits_count+1,
                              n=case when excluded.day is not null and
                                   (visits.day is null or excluded.day>visits.day)
                                 then excluded.n else visits.n end,
                              day=coalesce(max(visits.day,excluded.day),visits.day,excluded.day)""",
                       (customer, entry["day"] if entry["valid"] else None, entry["row"]))
        if kind == "customers":
            close = operating.day(choices["through"])
            short = (close - operating.day(earliest)).days < choices["cycle"]
            for valid in ("is not null", "is null"):
                for k, d, n, visits in db.execute(f"select k, day, n, visits_count from visits where day {valid} order by k"):
                    days = (close - operating.day(d)).days if d else None
                    state = ("unknown" if short or days is None else
                             "late" if days >= choices["cycle"] else "current")
                    yield dict(customer=k, last=d, days=days, state=state, rowCount=visits,
                               rows=refs[k] if summary["rows"] <= SHOW else [n]), None

    def counted(db):
        for item, raw in population(db):
            summary["groups"] += 1
            summary["total"] += int(item["state"] == flag)
            summary["missing"] |= item["state"] == "unknown"
            if len(first) < SHOW:
                first.append((item, raw))
            yield item, raw

    def priority(pair):
        item = pair[0]
        label = (item["sku"] + " · " + item["id"] if kind == "stock" else
                 item["customer"] if kind == "customers" else item["id"])
        return item["state"] != flag, -(item.get(money) or 0), label

    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("pragma temp_store=memory")
            best = heapq.nsmallest(SHOW, counted(db), key=priority)
        shown = first if summary["groups"] <= SHOW else best
        items = [r for r, _ in shown]
        if kind != "customers":
            raw_rows = [raw for _, raw in shown]
        elif summary["rows"] > SHOW:
            needed = {item["rows"][0] for item in items}
            raw_rows = [raw for _, raw in stream() if raw[0] in needed]
            check(len(raw_rows) == len(needed), "changed")
        part.update(rows=raw_rows, total=summary["rows"])
        gaps = [[kind, "", "coverage" if kind == "customers" else "missing"]] if summary["missing"] else []
        summary["gapCount"] = len(gaps)
        return items, gaps, summary
    except (ValueError, Stop, OverflowError, KeyError, TypeError) as exc:
        part.update(rows=[], total=0)
        code = str(exc) if isinstance(exc, Stop) else "reconcile"
        return ([], [[kind, "" if code == "boolean" else location[0], code]],
                dict(rows=0, groups=0, total=0, missing=True, gapCount=1))
