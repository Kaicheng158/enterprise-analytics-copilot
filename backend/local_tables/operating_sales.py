"""Full-scope weekly rankings from daily totals or signed transaction lines.

Only mapped cells are used. The index is private to a single short-lived worker.
No SQL or identifiers come from the file. Limit presentation after aggregation.
"""
import base64
import binascii
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
from functools import lru_cache
import hashlib
from heapq import merge
import hmac
from itertools import groupby
import json
from math import ulp
from operator import itemgetter
import re

from . import operating
from .import_index import _memory, Fingerprints
from .reader import MAX_COLS, MAX_ROWS, ExcelDate, Stop, check, tables
from .weekly import calendar, cents, column_name


@lru_cache(maxsize=4096)
def sale_day(value, excel):
    """Transaction timestamps describe the local accounting day, without timezone inference."""
    if excel and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,14})?", value):
        return calendar(value.partition(".")[0], True)
    if re.fullmatch(r"[0-9]{4}/[0-9]{1,2}/[0-9]{1,2}(?:[ T].*)?", value):
        y, m, rest = value.split("/")
        d, t = re.split(r"(?=[ T])", rest, maxsplit=1) if len(rest) > 2 else (rest, "")
        value = f"{y}-{int(m):02d}-{int(d):02d}{t}"
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{1,2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?", value):
        if value[12] == ":":
            value = value[:11] + "0" + value[11:]
        try:
            datetime.fromisoformat(value)
        except ValueError:
            raise Stop("date") from None
        value = value[:10]
    return calendar(value, False)


@lru_cache(maxsize=4096)
def slash_days(value):
    """Year-last text in a transaction column. Never use the machine locale."""
    match = re.fullmatch(r"([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})([ T].+)?", value)
    if not match:
        return None
    a, b, year, clock = match.groups()
    candidates = {}
    for order, month, day in (("mdy", a, b), ("dmy", b, a)):
        try:
            candidates[order] = sale_day(f"{year}-{month.zfill(2)}-{day.zfill(2)}{clock or ''}", False)
        except (Stop, ValueError):
            pass
    return candidates


def _anchor(path, opt, col):
    """Only needed for an ambiguous prefix. Stop at the first decisive date.

    The strict main pass still checks every row against this order, including
    rows outside the chosen window. No raw lookahead buffer or client hint.
    """
    for _, _, rows in tables(path, [opt["sheet"]], lambda *_: None):
        for n, row, formulas in rows:
            check(n <= MAX_ROWS + opt["header"] and len(row) <= MAX_COLS, "limit")
            if n <= opt["header"] or col in formulas or col >= len(row):
                continue
            value = row[col].strip()
            if len(value) <= 80:
                candidates = slash_days(value)
                if candidates and len(candidates) == 1:
                    return next(iter(candidates))
    raise Stop("date")


@lru_cache(maxsize=4096)
def _unit_price(value, excel):
    check(re.fullmatch(r"-?[0-9]{1,10}(?:\.[0-9]{1,18})?(?:[Ee][+-]?[0-9]{1,2})?", value), "money")
    price = Decimal(value)
    check(abs(price) <= 10**10, "money")
    if excel and price.as_tuple().exponent < -10:
        # Excel may serialize 1.95 as 1.9500000000000002. Accept a
        # representational neighbour only, not an arbitrary price rounded to
        # cents. Subsequent multiplication still has to yield exact cents.
        nearest = price.quantize(Decimal("0.0000000001"))
        error = abs(price-nearest)
        if error and error <= min(Decimal("1e-12"), Decimal.from_float(ulp(float(price)))):
            return nearest, 1
    return price, 0


def transaction_amount(quantity, value, excel):
    price, normalized = _unit_price(value, excel)
    check(quantity >= 0 or price >= 0, "money")
    # Multiplication in unbounded integers avoids Decimal context rounding.
    numerator, denominator = price.as_integer_ratio()
    amount, remainder = divmod(numerator * quantity * 100, denominator)
    check(not remainder and abs(amount) <= 10**10, "money")
    return amount, normalized


# For a daily ledger, a product/day collision cannot be silently summed. Genuine
# transaction lines may share the same product and day. SQL NULL propagates
# unavailable cost/refund values and is never replaced with a zero.
_UPSERT = """
INSERT INTO totals VALUES (?,?,?,?,?,?,?,1,?,?,?,?)
ON CONFLICT(w,sku) DO UPDATE SET
    mask=mask|excluded.mask, qty=qty+excluded.qty,
    positive=positive+excluded.positive, refund=refund+excluded.refund,
    cost=cost+excluded.cost, n=n+1,
    refs=CASE WHEN ? THEN refs ELSE refs || ',' || excluded.refs END,
    reversal=CASE WHEN excluded.worst>worst THEN excluded.reversal ELSE reversal END,
    worst=MAX(worst,excluded.worst),
    sample=CASE WHEN qty=0 AND excluded.qty>0 THEN excluded.sample ELSE sample END
WHERE ? OR (mask&excluded.mask)=0
"""


def _record_values(row, mapping, formulas, number, marker, letters):
    fields = {}
    for role, col in mapping.items():
        marker[0] = letters[role] + str(number)
        check(col not in formulas, "formula")
        raw = row[col] if col < len(row) else ""
        check(len(raw) <= 80, "limit")
        if role != "day":
            check(not isinstance(raw, ExcelDate), "date_measure")
        fields[role] = raw.strip()
    return fields


class _RollingIndex:
    """One private, bounded ID index for the selected period and its predecessor.

    Shared only with the server, never part of public choices or report.
    Use 128-bit keyed tokens for duplicate detection. Keep raw IDs and source
    values out of the baseline. A collision conservatively stops the check.
    """
    WIDTH = 16

    def __init__(self, request, single, has_id, ids):
        check(type(request) is dict and set(request) - {"adjacent", "summaryOnly"} == {"key", "prior", "watch"}, "confirm")
        self.summary_only = request.get("summaryOnly", False)
        check(type(self.summary_only) is bool, "confirm")
        self.adjacent = request.get("adjacent", False)
        check(type(self.adjacent) is bool and (not self.adjacent or single), "confirm")
        key, prior, watch = request["key"], request["prior"], request["watch"]
        check(type(key) is str and re.fullmatch("[a-f0-9A-F]{64}", key), "confirm")
        check(type(watch) is list and len(watch) <= 60 and
              all(operating.key(s) for s in watch) and len(set(watch)) == len(watch), "confirm")
        check(type(prior) is str and bool(prior) == (has_id and single)
              and len(prior) <= ((self.WIDTH * MAX_ROWS + 2)//3)*4, "confirm")
        self.mac = hmac.new(bytes.fromhex(key), b"eac/rolling/record-id/v1\0", "sha256")
        self.ids, self.tokens = ids, None if single else bytearray()
        self.has_id, self.watch = has_id, watch
        if prior:
            # Load previous IDs in chunks divisible by both token width and
            # Base64's 3-byte input blocks. Avoid a second full decoded copy.
            block = 64 * 1024
            for offset in range(0, len(prior), block):
                chunk = prior[offset:offset+block]
                try:
                    data = base64.b64decode(chunk, validate=True)
                except (binascii.Error, ValueError):
                    raise Stop("confirm") from None
                check(len(data) % self.WIDTH == 0 and
                      (offset + block >= len(prior) or "=" not in chunk), "confirm")
                for pos in range(0, len(data), self.WIDTH):
                    check(not ids.repeated(data[pos:pos+self.WIDTH]), "confirm")

    def repeated(self, record_id):
        mac = self.mac.copy()
        mac.update(record_id.encode())
        token = mac.digest()[:self.WIDTH]
        if self.tokens is not None:
            self.tokens.extend(token)
        return self.ids.repeated(token)

    def snapshot(self, db, weeks, items, subtract, complete):
        # Scan all grouped data by the (week, sku) primary key. Neither the
        # coverage test nor the numeric fingerprint depends on the top list.
        watch = self.watch or [item["sku"] for item in items if item["week"] == weeks[-1]["week"]][:3]
        wanted = set(watch)
        fingerprint = hashlib.sha256()
        coverage, watched = [], []
        for index, week in enumerate(weeks):
            names = hashlib.sha256()
            fingerprint.update(week["week"].encode())
            for row in db.execute("""
                    SELECT sku, mask, qty, positive, refund, cost, n
                    FROM totals WHERE w=? ORDER BY sku""", (index,)):
                sku, mask, qty, sales, refunds, cost, count = row
                names.update(sku.encode() + b"\0")
                fingerprint.update(json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode())
                if sku in wanted:
                    net, contribution = _value(sales, refunds, cost, subtract)
                    watched.append(dict(week=week["week"], sku=sku, qty=qty, sales=sales, refunds=refunds,
                                        net=net, cost=cost, contribution=contribution,
                                        days=mask.bit_count(), rowCount=count))
            coverage.append(names.hexdigest())
        return dict(ids=base64.b64encode(self.tokens).decode("ascii") if self.tokens else "",
                    coverage=coverage, watched=watched, watch=watch, hasId=self.has_id,
                    complete=complete and all(w["days"] == 7 for w in weeks),
                    fingerprint=fingerprint.hexdigest())


def _stream(db, path, opt, mapping, choices, start, end, marker, gaps, ids):
    from .operating_import import as_date
    tx = opt["transactions"]
    gross = choices["basis"] == "gross"
    count = included = gap_count = normalized = 0
    cached_rows = {}
    # Only re-read week two for a server-verified same-source, same-mapping
    # transaction review. The earlier IDs are already in the signed index.
    lower = start - timedelta(days=7) if tx and getattr(ids, "adjacent", False) else start
    order = None
    letters = {k:column_name(v) for k,v in mapping.items()}
    for _, enc, rows in tables(path, [opt["sheet"]], lambda *_:None, preserve=True,
                               reject_booleans=set(mapping.values())):
        for number, row, formulas in rows:
            if number <= opt["header"]:
                continue
            marker[0] = str(number)
            check(number <= MAX_ROWS + opt["header"] and len(row) <= MAX_COLS, "limit")
            if not any(s.strip() for s in row):
                continue
            count += 1
            fields = _record_values(row, mapping, formulas, number, marker, letters)
            marker[0] = letters["day"] + str(number)
            dates = slash_days(fields["day"]) if tx else None
            if dates is None:
                day = (sale_day if tx else as_date)(fields["day"], enc == "xlsx")
            else:
                check(dates, "date")
                if order is None:
                    order = next(iter(dates)) if len(dates) == 1 else _anchor(path, opt, mapping["day"])
                check(order in dates, "date")
                day = dates[order]
            if day < lower or day > end:
                check(choices.get("period","pair") != "pair", "period")
                continue
            if "currency" in fields:
                marker[0] = letters["currency"] + str(number)
                check(fields["currency"] == choices["currency"], "currency")
            if day >= start and "id" in fields:
                marker[0] = letters["id"] + str(number)
                check(not ids.repeated(operating.key(fields["id"])), "duplicate")
            marker[0] = letters["sku"] + str(number)
            sku = operating.key(fields["sku"])
            marker[0] = letters["qty"] + str(number)
            check(re.fullmatch(r"-?[0-9]{1,8}" if tx else r"[0-9]{1,8}", fields["qty"]), "units")
            qty = int(fields["qty"])
            if tx:
                marker[0] = letters["price"] + str(number)
                amount, corrected = transaction_amount(qty, fields["price"], enc == "xlsx")
                normalized += corrected
                sales, refund, cost = max(amount,0), max(-amount,0), None
                qty = qty if amount > 0 and qty > 0 else 0
            else:
                marker[0] = letters["sales"] + str(number)
                check(fields["sales"], "missing")
                sales = operating.amount(cents(fields["sales"]))
                money = {}
                for role in ("refund", "cost"):
                    if role in fields:
                        marker[0] = letters[role] + str(number)
                        if fields[role]:
                            money[role] = operating.amount(cents(fields[role]))
                        elif role == "cost" or gross:
                            gap_count += 1
                            if len(gaps) < 12:
                                gaps.append(["products", marker[0], "missing"])
                refund, cost = money.get("refund"), money.get("cost")
            w, d = divmod((day-start).days, 7)
            marker[0] = str(number)
            inserted = db.execute(_UPSERT, (w, sku, 1 << d, qty, sales, refund, cost,
                                            str(number), number, refund or 0, number, tx, tx))
            check(inserted.rowcount, "duplicate")
            if w < 0:
                continue
            included += 1
            # Cache raw cells for small inputs only. Later selected rows are replayed.
            if included <= 2_000:
                cached_rows[number] = [number, *(row[i] if i < len(row) else "" for i in mapping.values())]
    marker[0] = ""
    check(included, "period" if count else "empty")
    return count, included, gap_count, cached_rows, normalized


def _value(sales, refunds, cost, subtract):
    for value in (sales, refunds, cost):
        check(value is None or value < 2**52, "limit")
    net = sales if not subtract else None if refunds is None else sales-refunds
    contribution = None if cost is None or net is None else net-cost
    check(contribution is None or abs(contribution) < 2**52, "limit")
    return net, contribution


def _week(db, w, first_day, tx, subtract, rankable):
    # NULL-sensitive totals rather than SUM's default of skipping NULLs.
    count, rows, peak, qty, sales, refund, cost = db.execute("""
        SELECT count(*), sum(n), max(qty), sum(qty), sum(positive),
               CASE WHEN count(refund)=count(*) THEN sum(refund) END,
               CASE WHEN count(cost)=count(*) THEN sum(cost) END
        FROM totals WHERE w=?""", (w,)).fetchone()
    week = first_day.isoformat()
    through = (first_day + timedelta(days=6)).isoformat()
    if not count:
        return [], 0, dict(week=week, through=through, rows=0, days=0, items=0, qty=None, sales=None,
                           refunds=None, net=None, cost=None, contribution=None)
    mask = 0
    for bits, in db.execute("SELECT DISTINCT mask FROM totals WHERE w=?", (w,)):
        mask |= bits
    net, value = _value(sales, refund, cost, subtract)
    stats = dict(week=week, through=through, rows=rows, days=mask.bit_count(), items=count, qty=qty,
                 sales=sales, refunds=refund, net=net, cost=cost, contribution=value)
    # Within all ties, surface the greatest exposures first, counting every flag.
    exposure = "refund" if tx else "cost+refund-positive" if subtract else "cost-positive"
    total = 0
    if peak and rankable:
        total, = db.execute(f"SELECT count(*) FROM totals WHERE w=? AND qty=? AND {exposure}>0",
                            (w,peak)).fetchone()
    products = []
    previous = rank = None
    # Preserve the complete original output for small daily sheets.
    limit = 100 if count <= 100 and not tx else 20
    for sku, bits, qty, sales, refund, cost, n, refs, reversal, worst, sample in db.execute(f"""
            SELECT sku,mask,qty,positive,refund,cost,n,refs,reversal,worst,sample
            FROM totals WHERE w=? ORDER BY qty DESC, CASE WHEN qty=? AND {exposure}>0
                THEN {exposure} ELSE 0 END DESC, sku LIMIT ?""", (w,peak,limit)):
        if qty != previous:
            previous, rank = qty, len(products)+1
        net, value = _value(sales, refund, cost, subtract)
        if tx:
            numbers = [reversal,sample] if worst and reversal != sample else [sample]
        else:
            numbers = [int(v) for v in refs.split(",")]
        products.append(dict(week=week, sku=sku, qty=qty, sales=sales, refunds=refund, net=net,
                             cost=cost, contribution=value, rows=numbers, rowCount=n, days=bits.bit_count(),
                             leader=rankable and qty==peak and qty>0, rank=rank if rankable else None))
    return products, total, stats


def _change(earlier, later):
    """Percent of observed net, never a forecast or a like-for-like assertion."""
    delta = later - earlier
    growth = None
    if earlier > 0:
        # Round the exact integer fraction once (half away from zero). Do not
        # expose floats or turn a tiny negative change into negative zero.
        points, remainder = divmod(abs(delta) * 10_000, earlier)
        points += 2 * remainder >= earlier
        sign = "-" if delta < 0 and points else ""
        growth = f"{sign}{points//100}.{points%100:02d}"
    return dict(net=[earlier, later], delta=delta, growth=growth)


def _investigate(db, periods, first_week=0):
    """Join both weeks by SKU without re-reading the file or building a second index.

    Each input cursor walks one range of the (week, sku) primary key. Only
    the three largest absolute changes and one reversal exposure survive.
    Missing SKU-weeks contribute no lines to the observed sum. Presence is
    recorded separately, so an absent observation isn't a verified zero.
    """
    streams = [db.execute("""
        SELECT sku, w-?, positive-refund, refund, reversal, sample, mask
        FROM totals WHERE w=? ORDER BY sku""", (first_week, w+first_week)) for w in (0, 1)]
    focus, drivers = None, []
    top = ties = reversals = count = 0
    same_products = True
    totals = [0, 0]
    days = [[0] * 7 for _ in range(2)]
    focus_masks = [0, 0]
    for sku, group in groupby(merge(*streams), key=itemgetter(0)):
        net, refunds, masks = [0, 0], [0, 0], [0, 0]
        examples, reversal_rows = [], []
        for _, w, value, refund, reversal, sample, mask in group:
            net[w], refunds[w], masks[w] = value, refund, mask
            totals[w] += value
            if refund:
                reversal_rows.append(reversal)
            examples.append(sample)
            while mask:
                days[w][(mask & -mask).bit_length() - 1] += 1
                mask &= mask - 1
        same_products &= all(masks)
        exposure = sum(refunds)
        reversals += exposure
        count += exposure > 0
        delta = net[1] - net[0]
        # Both cursor ranges are SKU-ordered, so the first equal candidate
        # wins deterministically regardless of the original line order.
        if top and exposure == top:
            ties += 1
        driver = delta and (len(drivers) < 3 or abs(delta) > abs(drivers[-1]["delta"]))
        if not driver and exposure <= top:
            continue
        candidate = dict(sku=sku, net=net, refunds=refunds, delta=delta,
                         rows=list(dict.fromkeys(reversal_rows + examples)), refundRows=reversal_rows,
                         present=[bool(mask) for mask in masks])
        if exposure > top:
            focus, top, ties, focus_masks = candidate, exposure, 1, masks
        if driver:
            drivers.append(candidate)
            drivers.sort(key=lambda item: -abs(item["delta"]))
            del drivers[3:]
    check(totals == [period["net"] for period in periods]
          and reversals == sum(period["refunds"] for period in periods), "reconcile")
    reasons = []
    if any(p["days"] < 7 for p in periods):
        reasons.append("coverage")
    if not same_products:
        reasons.append("products")
    adjusted = None
    if focus:
        # Removing the entire SKU on both sides may empty one or both weeks.
        # Excluding only its negative lines would fabricate a better result.
        remaining = [sum(n > ((mask >> d) & 1) for d, n in enumerate(week))
                     for week, mask in zip(days, focus_masks)]
        if all(remaining):
            adjusted = _change(*(v - s for v, s in zip(totals, focus["net"])))
            adjusted["days"] = remaining
    return dict(_change(*totals), rule="signed-net-review-v1", reasons=reasons,
                reversalCount=count, reversals=reversals, focus=focus, focusTies=ties,
                adjusted=adjusted, drivers=drivers)


def _evidence(path, opt, mapping, items, cached, investigation):
    order = sorted(items, key=lambda r: not (r["leader"] and
                   (r["refunds"] if opt["transactions"] else (r["contribution"] or 0) < 0)))
    if investigation:
        if investigation["focus"]:
            order.append(investigation["focus"])
        order.extend(investigation["drivers"])
    numbers = list(dict.fromkeys(n for item in order for n in item["rows"]))
    needed = set(numbers) - cached.keys()
    if not opt["transactions"] and not needed:
        numbers.sort()  # small whole sheets keep the original file order
    if needed:
        # Replay only for selected references past the bounded cache. The
        # complete source has already passed a strict validation scan.
        for _, _, rows in tables(path, [opt["sheet"]], lambda *_:None, preserve=True,
                                 reject_booleans=set(mapping.values())):
            for number, row, _ in rows:
                if number in needed:
                    cached[number] = [number, *(row[i] if i < len(row) else "" for i in mapping.values())]
                    needed.remove(number)
                    if not needed:
                        break
        check(not needed, "changed")
    return [cached[n] for n in numbers]


def evaluate_sales(path, opt, mapping, choices, part, *, rolling=None, snapshot=None):
    period = choices.get("period","pair")
    tx = opt["transactions"]
    subtract = tx or choices["basis"] == "gross"
    gaps, marker = [], [""]
    # A signed unit price is not a confirmed gross daily total or a cost
    # ledger. Never subtract a separate refund or infer a contribution.
    try:
        end = operating.day(choices["through"])
        weeks = 1 if period == "single" else 2
        start = end - timedelta(days=7 * weeks - 1)
        check(period != "pair" or start.weekday() == 0, "period")
        with closing(_memory()) as db:
            db.execute("""CREATE TABLE totals (
                w INTEGER, sku TEXT, mask INTEGER, qty INTEGER, positive INTEGER, refund INTEGER,
                cost INTEGER, n INTEGER, refs TEXT, reversal INTEGER, worst INTEGER, sample INTEGER,
                PRIMARY KEY (w,sku)) WITHOUT ROWID""")
            # Release the duplicate index before encoding the private snapshot.
            with closing(Fingerprints()) as ids:
                index = _RollingIndex(rolling, weeks == 1, "id" in mapping, ids) if rolling is not None else None
                rows, included, gap_count, cache, normalized = _stream(
                    db, path, opt, mapping, choices, start, end, marker, gaps, index or ids)
            groups, = db.execute("SELECT count(*) FROM totals WHERE w>=0").fetchone()
            full = True
            if not tx:
                full = (included == 7 * groups and
                        (weeks == 1 or groups == 2 * db.execute("SELECT count(DISTINCT sku) FROM totals").fetchone()[0]))
                check(full or period != "pair", "coverage")
                if not full:
                    gaps.append(["products","","coverage"])
                    gap_count += 1
            items, periods, total = [], [], 0
            for w in range(weeks):
                subset, flags, stats = _week(db,w,start+timedelta(days=w*7),tx,subtract,full)
                items.extend(subset)
                periods.append(stats)
                total += flags
            investigation = (_investigate(db, periods)
                             if tx and weeks == 2 and all(w["rows"] for w in periods) else None)
            state = index.snapshot(db, periods, items, subtract, full) if index else None
            if tx and index and index.adjacent:
                _, _, previous = _week(db, -1, start - timedelta(days=7), True, True, True)
                if previous["rows"] and periods[0]["rows"]:
                    state["previous"] = previous
                    state["adjacent"] = _investigate(db, [previous, periods[0]], first_week=-1)
            summary_only = index and index.summary_only
            del index  # Release the binary tokens before replaying selected evidence.
        if any(s["contribution"] is None for s in periods):
            gaps.append(["products","","transaction_cost" if tx else "missing"])
            gap_count += 1
        # A retained summary never needs raw evidence. Avoid replaying an
        # entire large workbook a second time just to discard those rows.
        part.update(rows=[] if summary_only else _evidence(path,opt,mapping,items,cache,investigation),
                    total=rows)
        if state is not None:
            snapshot.update(state)
        stats = dict(rows=rows, included=included, excluded=rows-included, groups=groups,
                     transactions=tx, normalizedPrices=normalized, total=total, weeks=periods,
                     missing=bool(gaps), gapCount=gap_count)
        if investigation:
            stats["investigation"] = investigation
        return items, gaps, stats
    except (ValueError, Stop, OverflowError, KeyError, TypeError) as exc:
        code = str(exc) if isinstance(exc,Stop) else "reconcile"
        part.update(rows=[], total=0)
        stats = dict(rows=0, included=0, excluded=0, groups=0, transactions=tx,
                     normalizedPrices=0, total=0, weeks=[], missing=True, gapCount=1)
        return [], [["products", "" if code=="boolean" else marker[0], code]], stats
