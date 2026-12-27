"""Bounded operating checks. Amounts are integer AUD cents, dates UTC, inclusive close.
The imported-file adapter supplies its own closing date and reconciled amounts.
"""

from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
import json

START = "2026-03-09"
END = "2026-03-22"
DEFAULT = dict(refund="settlement", cost="line", cycle=30, age=60)
# Sale amount is after discounts and before any refunds. Cost is net of recoveries.
EXAMPLE = {
    "currency": "AUD", "from": "2025-09-01", "through": END,
    "orders": [
        dict(id="L1", day="2026-03-11", sku="Cloud Tote", qty=100, sales=20000, cost=12000),
        dict(id="L2", day="2026-03-14", sku="Day Pack", qty=50, sales=15000, cost=10000),
    ],
    "refunds": [dict(id="R1", line="L1", day="2026-03-17", amount=10000)],
    "purchases": [
        dict(id="P1", customer="C-014", day="2026-02-10", valid=True),
        dict(id="P2", customer="C-014", day="2026-03-14", valid=False),
        dict(id="P3", customer="C-038", day="2026-03-15", valid=True),
    ],
    "lots": [
        dict(id="B1", sku="City Sling", received="2025-12-22", asof=END, onhand=40, unit=800, shipped=0),
        dict(id="B2", sku="Day Pack", received="2026-03-21", asof=END, onhand=20, unit=600, shipped=0),
        dict(id="B3", sku="Cloud Tote", received="2026-01-11", asof=END, onhand=0, unit=700, shipped=100),
    ],
    "invoices": [
        dict(id="I1", due="2026-03-01", amount=50000, disputed=False),
        dict(id="I2", due="2026-03-25", amount=25000, disputed=False),
        dict(id="I3", due="2026-02-28", amount=20000, disputed=True),
    ],
    "allocations": [
        dict(id="A1", invoice="I1", day="2026-03-20", kind="receipt", amount=20000),
        dict(id="A2", invoice="I1", day="2026-03-21", kind="credit", amount=5000),
    ],
}


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def check(ok):
    if not ok:
        raise ValueError("operating_evidence")


def rules(value):
    check(type(value) is dict and value.keys() == DEFAULT.keys())
    check(value["refund"] in ("settlement", "order") and value["cost"] in ("line", "unit"))
    check(type(value["cycle"]) is int and 7 <= value["cycle"] <= 120)
    check(type(value["age"]) is int and 14 <= value["age"] <= 180)
    return value.copy()


def day(s):
    check(type(s) is str and len(s) == 10)
    d = date.fromisoformat(s)
    check(d.isoformat() == s)
    return d


def amount(n):
    check(type(n) is int and 0 <= n <= 10**10)
    return n


def key(s):
    check(type(s) is str and 0 < len(s) <= 80 and s.strip() == s and s.isprintable())
    return s


def unique(rows):
    check(type(rows) is list and len(rows) <= 2000)
    keys = [key(row["id"]) for row in rows]
    check(len(keys) == len(set(keys)))
    return dict(zip(keys, rows))


def contributions(source, options):
    orders = unique(source["orders"])
    refunds = defaultdict(int)
    totals = defaultdict(lambda: [0, 0, 0, 0])
    start, end = day(START), day(END)

    def bucket(d, sku):
        return totals[((d - start).days // 7, sku)]

    for line in orders.values():
        d = day(line["day"])
        sku = key(line["sku"])
        qty = amount(line["qty"])
        check(qty > 0 and d >= day(source["from"]))
        if start <= d <= end:
            cell = bucket(d, sku)
            cell[0] += qty
            cell[1] += amount(line["sales"])
            cell[3] += amount(line["cost"]) * (qty if options["cost"] == "unit" else 1)
    for credit in unique(source["refunds"]).values():
        settled = day(credit["day"])
        if settled > end:
            continue
        line = orders[credit["line"]]
        placed = day(line["day"])
        check(placed <= settled)
        value = amount(credit["amount"])
        refunds[line["id"]] += value
        check(refunds[line["id"]] <= amount(line["sales"]))
        d = settled if options["refund"] == "settlement" else placed
        if start <= d <= end:
            bucket(d, line["sku"])[2] += value
    check(totals)
    rows = []
    for week in (0, 1):
        peak = max((v[0] for (w, _), v in totals.items() if w == week), default=0)
        for (w, sku), (qty, sales, refund, cost) in sorted(totals.items()):
            if w == week:
                rows.append(dict(week=(start + timedelta(days=7*w)).isoformat(), sku=sku,
                                 qty=qty, sales=sales, refunds=refund, cost=cost,
                                 contribution=sales-refund-cost, leader=qty == peak and qty > 0))
    return rows


def customers(source, options, *, end=END):
    close = day(end)
    window = options["cycle"]
    recent = {}
    seen = set()
    for row in unique(source["purchases"]).values():
        d = day(row["day"])
        if d > close:
            continue
        customer = key(row["customer"])
        check(type(row["valid"]) is bool and d >= day(source["from"]))
        seen.add(customer)
        if row["valid"]:
            recent[customer] = max(d, recent.get(customer, d))
    check(seen)
    observed = (close - day(source["from"])).days
    return [dict(customer=k, last=d.isoformat(), days=(close-d).days,
                 state="unknown" if observed < window else "late" if (close-d).days >= window else "current")
            for k, d in sorted(recent.items())] + [
                dict(customer=k, last=None, days=None, state="unknown") for k in sorted(seen - recent.keys())]


def stock(source, options, *, end=END):
    out = []
    for lot in unique(source["lots"]).values():
        check(day(lot["asof"]) == day(end))
        units, shipped = amount(lot["onhand"]), amount(lot["shipped"])
        age = (day(end) - day(lot["received"])).days if lot.get("received") else None
        check(age is None or age >= 0)
        state = ("empty" if not units else "unknown" if age is None else
                 "new" if age < options["age"] else "moving" if shipped else "stale")
        value = amount(lot["unit"]) * units if state == "stale" and lot.get("unit") is not None else None
        if state == "stale" and value is None:
            state = "unknown"
        out.append(dict(id=lot["id"], sku=key(lot["sku"]), days=age, units=units, state=state,
                        tied=value, shipped=shipped))
    check(out)
    return out


def balances(source, *, end=END):
    bills = unique(source["invoices"])
    used = defaultdict(int)
    for row in unique(source["allocations"]).values():
        if day(row["day"]) > day(end):
            continue
        check(row["kind"] in ("credit", "receipt") and row["invoice"] in bills)
        used[row["invoice"]] += amount(row["amount"])
    out = []
    for k, bill in bills.items():
        balance = amount(bill["amount"]) - used[k]
        check(balance >= 0 and type(bill["disputed"]) is bool)
        days = (day(end) - day(bill["due"])).days if bill.get("due") else None
        state = ("paid" if not balance else "dispute" if bill["disputed"] else
                 "unknown" if days is None else "overdue" if days > 0 else "pending")
        out.append(dict(id=k, balance=balance, days=days, state=state))
    check(out)
    return out


def run(source, options):
    options = rules(options)
    check(source["currency"] == "AUD" and day(source["through"]) >= day(END)
          and day(source["from"]) <= day(START))
    result = {}
    missing = []
    for name, calc in (("products", contributions), ("customers", customers),
                       ("stock", stock), ("invoices", lambda s, _: balances(s))):
        try:
            result[name] = calc(source, options)
        except (KeyError, TypeError, ValueError, OverflowError):
            result[name] = []
        if not result[name] or any(r.get("state") == "unknown" for r in result[name]):
            missing.append(name)
    return prioritize(result, missing)


def prioritize(result, missing):
    findings = []
    for p in result["products"]:
        if p["leader"] and p["contribution"] is not None and p["contribution"] < 0:
            findings.append(("loss", p["sku"], -p["contribution"], p["week"]))
    for group, flag, ref, money in (("invoices", "overdue", "id", "balance"),
                                    ("stock", "stale", "sku", "tied"),
                                    ("customers", "late", "customer", None)):
        for row in result[group]:
            if row["state"] == flag:
                subject = row[ref] + " · " + row["id"] if group == "stock" else row[ref]
                findings.append((flag, subject, row.get(money), row["days"]))
    # A loss on current sales is actionable first. Distinct exposures are never added.
    findings.sort(key=lambda f: (f[0] != "loss", -(f[2] or 0), f[1]))
    return dict(**result, total=len(findings), findings=[list(f) for f in findings[:3]], missing=missing,
                state="review" if findings else "incomplete" if missing else "clear")


def differences(previous, proposed):
    changes = []
    for name, keys, fields in (("products", ("week", "sku"), ("contribution",)),
                               ("customers", ("customer",), ("state",)),
                               ("stock", ("id",), ("state", "tied")),
                               ("invoices", ("id",), ("state", "balance"))):
        def indexed(report):
            return {tuple(r[k] for k in keys): r for r in report[name]}
        before, after = indexed(previous), indexed(proposed)
        for item in sorted(before.keys() | after.keys()):
            for field in fields:
                a, b = before.get(item, {}).get(field), after.get(item, {}).get(field)
                if a != b:
                    changes.append([name, " · ".join(item), field, a, b])
    return changes
