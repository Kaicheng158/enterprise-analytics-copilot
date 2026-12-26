"""Public weekly-v4 trial. Independent of estimated profit, planner and saved reports."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
import hmac
import json
from pathlib import Path
import re
import resource
import signal
import sys
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from .reader import ExcelDate, Stop, catalog, check, tables

RULE = "weekly-v4"
HEADERS = ["RecordID", "Date", "Product", "Quantity", "SalesAmount", "RefundAmount",
           "NetVariableCost", "Currency", "Deadline"]
LIMIT = 2 * 1024**2
MAX_RESPONSE = 4 * 1024**2
ZONES = ("Australia/Melbourne", "Asia/Shanghai", "UTC")
ERRORS = {"format", "limit", "schema", "duplicate", "grain", "date", "money", "currency",
          "deadline", "confirm", "resource", "boolean", "coverage", "period"}


def column_name(index):
    # The shared reader accepts A..BL (64 columns).
    check(type(index) is int and 0 <= index < 64, "schema")
    return (chr(64 + index // 26) if index >= 26 else "") + chr(65 + index % 26)


def validate_mapping(value):
    check(type(value) is dict and set(value) == {"sheet", "header", "cols", "currency", "costMode"}, "confirm")
    cols = value["cols"]
    check(type(value["sheet"]) is int and 0 <= value["sheet"] < 8
          and type(value["header"]) is int and 1 <= value["header"] <= 20
          and type(cols) is list and len(cols) == len(HEADERS), "confirm")
    used = [c for c in cols if c is not None]
    check(all(type(c) is int and 0 <= c < 64 for c in used)
          and len(used) == len(set(used))
          and all(cols[i] is not None for i in (1, 2, 3, 4)), "confirm")
    currency = value["currency"]
    check((cols[7] is not None and currency is None)
          or (cols[7] is None and type(currency) is str and re.fullmatch("[A-Z]{3}", currency)), "confirm")
    check(value["costMode"] == "line" or (value["costMode"] == "unit" and cols[6] is not None), "confirm")
    return value


def safe_error(code):
    # Never return arbitrary parser text, source values or unverified references.
    if isinstance(code, str) and code in ERRORS:
        return code
    if isinstance(code, str) and re.fullmatch(
            r"(?:date_measure:[D-G]|mapped_date:[D-G]:(?:[A-Z]|A[A-Z]|B[A-L]))[1-9][0-9]{0,3}", code):
        if 2 <= int(re.search(r"[0-9]+$", code)[0]) <= 2001:
            return code
    return "format"


def cents(value, *, signed=False):
    if not value:
        return None
    check(re.fullmatch(r"-?[0-9]{1,14}(?:\.[0-9]{1,2})?", value), "money")
    amount = int(Decimal(value) * 100)
    check(signed or amount >= 0, "money")
    return amount


def display(value):
    return None if value is None else format(Decimal(value) / 100, ".2f")


def calendar(value, excel, *, minute=False):
    code = "deadline" if minute else "date"
    if excel and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,14})?", value):
        # The workbook catalog rejects the alternate 1904 epoch.
        minutes = Decimal(value) * 1440
        check(abs(minutes - round(minutes)) < Decimal("0.00001"), code)
        parsed = datetime(1899, 12, 30) + timedelta(minutes=round(minutes))
        check(minute or not (parsed.hour or parsed.minute), code)
    else:
        try:
            parsed = datetime.fromisoformat(value)
            literal = parsed.isoformat(timespec="minutes") if minute else parsed.date().isoformat()
            # OOXML t="d" may include a zero time component. Do not silently
            # truncate a non-midnight day, fractional time or timezone.
            if isinstance(value, ExcelDate) and value == parsed.isoformat(timespec="seconds"):
                check(not (parsed.second or parsed.microsecond) and (minute or not (parsed.hour or parsed.minute)), code)
            else:
                check(literal == value, code)
            check(parsed.tzinfo is None, code)
        except ValueError:
            raise Stop(code) from None
    check(1901 <= parsed.year <= 9998, code)
    return parsed if minute else parsed.date()


def instant(local, zone):
    # Reject both missing and ambiguous wall times instead of silently choosing a DST fold.
    first = local.replace(tzinfo=zone)
    check(first.utcoffset() == first.replace(fold=1).utcoffset(), "deadline")
    return int(first.timestamp())


@dataclass(frozen=True)
class Entry:
    row: int
    raw: list
    day: date
    product: str
    units: int
    sales: int
    refund: int | None
    cost: int | None

    def amount(self, gross):
        if self.cost is None or (gross and self.refund is None):
            return None
        return self.sales - (self.refund if gross else 0) - self.cost


def read(path, mapping=None):
    check(0 < path.stat().st_size <= LIMIT, "limit")
    excel = path.suffix == ".xlsx"
    if excel:
        with ZipFile(path) as archive:
            check(sum(i.file_size for i in archive.infolist()) <= 16 * 1024**2, "limit")
    sheets = catalog(path)
    if mapping is None:
        check(len(sheets) == 1, "schema")
        sheet, header, cols = 0, 1, list(range(len(HEADERS)))
    else:
        validate_mapping(mapping)
        sheet, header, cols = mapping["sheet"], mapping["header"], mapping["cols"]
        check(sheet < len(sheets) <= 8, "schema")
        from .weekly_mapping import discover
        candidates = discover(path)["sheets"]
        check(any(s["index"] == mapping["sheet"] and s["header"] == mapping["header"]
                  for s in candidates), "schema")
    entries, excluded, deadlines = [], [], {}
    ids, keys, currencies = set(), set(), set()
    selected = frozenset(c for c in cols if c is not None)
    for _, encoding, rows in tables(path, [sheet], lambda *_: None, preserve=True,
                                    reject_booleans=selected if mapping else True):
        check(encoding in ("utf-8-sig", "xlsx"))
        head = next((row for row in rows if row[0] >= header), None)
        check(head and head[0] == header and not head[2], "schema")
        titles = head[1]
        if mapping is None:
            check(titles == HEADERS, "schema")
        check(len(titles) <= 64 and all(c is None or
              (c < len(titles) and titles[c].strip() and len(titles[c]) <= 64) for c in cols), "schema")
        for number, original, formulas in rows:
            check(not (formulas & selected if mapping else formulas))
            check(len(original) <= (64 if mapping else len(HEADERS)), "schema")
            check(number <= 2001, "limit")
            if not any(cell.strip() for cell in original):
                excluded.append(number)
                continue
            raw = [original[c] if c is not None and c < len(original) else "" for c in cols]
            check(all(len(cell) <= 64 for cell in raw), "limit")
            for index in (3, 4, 5, 6):
                if isinstance(raw[index], ExcelDate):
                    cell = column_name(cols[index]) + str(number)
                    raise Stop(f"mapped_date:{column_name(index)}:{cell}" if mapping else f"date_measure:{cell}")
            day_literal = raw[1].strip()
            if mapping:
                # Accept only unambiguous year-first business dates. Preserve
                # the original text in the evidence, including its delimiter.
                match = re.fullmatch(r"([0-9]{4})([-/])([0-9]{1,2})\2([0-9]{1,2})", day_literal)
                if match:
                    day_literal = f"{match[1]}-{match[3].zfill(2)}-{match[4].zfill(2)}"
                if cols[7] is None:
                    raw[7] = mapping["currency"]
                if cols[0] is None:
                    raw[0] = "auto-" + calendar(day_literal, excel).isoformat() + "-" + str(number)
            rid, _, product, qty, sales, refund, cost, currency, deadline = (s.strip() for s in raw)
            check(rid and product and rid.isprintable() and product.isprintable(), "grain")
            day = calendar(day_literal, excel)
            check(rid not in ids, "duplicate")
            check((product, day) not in keys, "grain")
            ids.add(rid)
            keys.add((product, day))
            currencies.add(currency)
            check(len(currencies) == 1 and re.fullmatch("[A-Z]{3}", currency), "currency")
            check(re.fullmatch("[0-9]{1,10}", qty), "grain")
            check(sales, "money")
            due = calendar(deadline, excel, minute=True) if deadline else None
            check(deadlines.setdefault(product, due) == due, "deadline")
            check(len(deadlines) <= 100 and len(entries) < 1400, "limit")
            net_cost = cents(cost, signed=True)
            if mapping and mapping["costMode"] == "unit" and net_cost is not None:
                net_cost *= int(qty)
            entries.append(Entry(number, raw, day, product, int(qty), cents(sales, signed=True),
                                 cents(refund), net_cost))
    check(entries, "schema")
    first = min(row.day for row in entries)
    start = first - timedelta(days=first.weekday())
    end = start + timedelta(days=13)
    check(max(row.day for row in entries) <= end, "date")
    scope = dict(start=start.isoformat(), end=end.isoformat(), currency=currencies.pop(),
                 rows=len(entries), products=len(deadlines), sheet=sheets[sheet][0])
    if mapping:
        scope["sourceMapping"] = dict(mapping, fields=[
            dict(field=key, column=column_name(c) if c is not None else None,
                 title=titles[c] if c is not None else None)
            for key, c in zip(HEADERS, cols, strict=True)])
    return entries, excluded, deadlines, scope


def summarize(group, index, gross, gaps):
    complete = len(group) == 7
    if not complete:
        gaps.append(f"days{index}")
    if any(r.cost is None for r in group):
        gaps.append(f"cost{index}")
    if gross and any(r.refund is None for r in group):
        gaps.append(f"refund{index}")

    def total(values):
        return sum(values) if complete and None not in values else None

    return dict(days=len(group), units=total([r.units for r in group]),
                sales=total([r.sales for r in group]), refund=total([r.refund for r in group]),
                cost=total([r.cost for r in group]), contribution=total([r.amount(gross) for r in group]))


def display_week(week):
    for key in ("sales", "refund", "cost", "contribution"):
        week[key] = display(week[key])
    return week


def candidate(rank, previous, current):
    amount, before = current["contribution"], previous["contribution"]
    if amount is not None:
        if rank is not None and rank <= 2 and current["units"] >= 100 and amount <= -10000:
            return "risk", -amount
        if (before is not None and before > 0 and amount - before >= 10000
                and previous["units"] > 0 and current["units"] * 5 >= previous["units"] * 6):
            return "opportunity", amount - before
    return None


def diagnose(path, op, *, basis=None, zone=None, asOf=None, mapping=None):
    # Discovery only returns column choices. It cannot publish a report or
    # suppress a validation error on the original canonical path.
    try:
        entries, excluded, deadlines, scope = read(path, mapping)
    except Stop as exc:
        if op != "inspect" or mapping is not None or str(exc) != "schema":
            raise
        from .weekly_mapping import discover
        return dict(mapping=discover(path))
    if op == "inspect":
        return dict(scope, sample=entries[0].raw)
    check(op in ("check", "evidence") and basis in ("gross", "net") and zone in ZONES
          and isinstance(asOf, str), "confirm")
    gross = basis == "gross"
    start = date.fromisoformat(scope["start"])
    tz = ZoneInfo(zone)
    local = calendar(asOf, False, minute=True)
    check(local.date() > date.fromisoformat(scope["end"]), "confirm")
    now = instant(local, tz)
    groups = defaultdict(list)
    records = []
    for entry in entries:
        check(not gross or entry.sales >= 0, "money")
        week = (entry.day - start).days // 7
        groups[entry.product, week].append(entry)
        if op == "evidence":
            records.append(dict(row=entry.row, product=entry.product, week=week,
                                values=entry.raw, contribution=display(entry.amount(gross))))
    # Rank over all current records, even when costs are missing. No rank on partial coverage.
    totals = {p: sum(r.units for r in groups[p, 1]) for p in deadlines if len(groups[p, 1]) == 7}
    ranked = len(totals) == len(deadlines)
    gaps, findings, items = [], [], []
    for product, deadline in sorted(deadlines.items()):
        reasons = []
        weeks = [summarize(groups[product, i], i, gross, reasons) for i in range(2)]
        rank = 1 + sum(v > totals[product] for v in totals.values()) if ranked else None
        if rank is None:
            reasons.append("rank")
        due = deadline.isoformat(timespec="minutes") if deadline else None
        if due is None:
            reasons.append("deadline")
            urgency = "unknown"
        else:
            seconds = instant(deadline, tz) - now
            urgency = "overdue" if seconds < 0 else "soon" if seconds <= 48 * 3600 else "later"
        if reasons:
            rows = groups[product, 0] + groups[product, 1]
            seen = {r.day for r in rows}
            missing_dates = [(start + timedelta(days=i)).isoformat() for i in range(14)
                             if start + timedelta(days=i) not in seen]
            missing_rows = sorted(r.row for r in rows if r.cost is None or (gross and r.refund is None))
            gaps.append(dict(product=product, reasons=reasons,
                             missingDates=missing_dates, missingRows=missing_rows))
        found = candidate(rank, *weeks)
        if found:
            kind, impact = found
            findings.append(dict(product=product, kind=kind, impact=display(impact),
                                 urgency=urgency, deadline=due))
        before, after = [w["contribution"] for w in weeks]
        delta = None if None in (before, after) else display(after - before)
        items.append(dict(product=product, rank=rank, weeks=[display_week(w) for w in weeks],
                          delta=delta, deadline=due))
    findings.sort(key=lambda f: (f["urgency"] != "soon", -Decimal(f["impact"]),
                                 f["deadline"] or "~", f["product"]))
    status = "findings" if findings else "insufficient" if gaps else "clear"
    result = dict(scope, rule=RULE, zone=zone, asOf=asOf, basis=basis, status=status,
                  formula="SalesAmount - " + ("RefundAmount - " if gross else "") + "NetVariableCost",
                  thresholds=dict(maxRank=2, minUnits=100, loss="100.00", growthPercent=20,
                                  minIncrease="100.00", urgentHours=48),
                  findings=findings[:3], totalFindings=len(findings), items=items, gaps=gaps, excluded=excluded)
    if mapping and mapping["costMode"] == "unit":
        result["formula"] = result["formula"].replace("NetVariableCost", "(Quantity * NetVariableCost)")
    if op == "evidence":
        result.update(headers=HEADERS, records=records)
    return result


def followup(path, *, basis, zone, asOf, nextAsOf, end, currency, products, ids, id_key=None, mapping=None):
    """Only the isolated reader receives the confirmed scope and checks the W2 file."""
    check(basis in ("gross", "net") and zone in ZONES, "confirm")
    start = date.fromisoformat(end) + timedelta(days=1)
    last = start + timedelta(days=6)
    tz = ZoneInfo(zone)
    before = calendar(asOf, False, minute=True)
    after = calendar(nextAsOf, False, minute=True)
    check(start <= before.date() <= last < after.date(), "period")
    check(instant(before, tz) < instant(after, tz), "period")
    entries, _, deadlines, scope = read(path, mapping)
    check(scope["currency"] == currency, "currency")
    check(set(deadlines) == set(products), "coverage")
    gross = basis == "gross"
    prior = set(ids)
    groups = defaultdict(list)
    for entry in entries:
        check(start <= entry.day <= last, "period")
        rid = entry.raw[0].strip()
        if id_key is not None:
            rid = hmac.digest(id_key.encode(), rid.encode(), "sha256").hex()
        check(rid not in prior, "duplicate")
        check(not gross or entry.sales >= 0, "money")
        groups[entry.product].append(entry)
    weeks = {}
    gaps = []
    for product, due in deadlines.items():
        if due is not None:
            instant(due, tz)
        # read() already enforces one record per (product, day).
        check(len(groups[product]) == 7, "coverage")
        weeks[product] = display_week(summarize(groups[product], 2, gross, []))
    # Only report blanks that prevent this week's contribution. Never include
    # identifiers or whole source rows in the next-week response.
    def physical(i):
        col = mapping["cols"][i] if mapping else i
        return column_name(col) if col is not None else None

    for entry in entries:
        location = dict(product=entry.product, date=entry.day.isoformat(), row=entry.row)
        if gross and entry.refund is None:
            gaps.append(dict(location, column=physical(5), field=HEADERS[5], reason="missing_refund"))
        if entry.cost is None:
            gaps.append(dict(location, column=physical(6), field=HEADERS[6], reason="missing_cost"))
    result = dict(nextStart=start.isoformat(), nextEnd=last.isoformat(), nextAsOf=nextAsOf,
                  nextRows=len(entries), currency=currency, weeks=weeks)
    if gaps:
        result["nextGaps"] = gaps
    return result


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform != "darwin":
        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    signal.alarm(25)
    try:
        options = json.load(sys.stdin)
        op = options.pop("op")
        path = Path(sys.argv[1])
        report = followup(path, **options) if op == "followup" else diagnose(path, op, **options)
        payload = json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode()
        check(len(payload) <= MAX_RESPONSE, "limit")
        sys.stdout.buffer.write(payload)
    except MemoryError:
        sys.exit(5)
    except Stop as exc:
        print(json.dumps({"error": safe_error(str(exc))}))
    except Exception:
        print('{"error":"format"}')
