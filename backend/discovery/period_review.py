"""Deterministic evidence selection on one authorized, receipt-verified series."""
from datetime import date
from fractions import Fraction
from statistics import median
import re


def require(ok):
    if not ok:
        raise ValueError("invalid evidence")


def cents(raw):
    require(isinstance(raw, str) and re.fullmatch(r"-?[0-9]{1,23}", raw))
    return int(raw)


def investigate(source, region=-1, policy="adaptive"):
    """No database, text, arbitrary tools or new authority. All indices bind to this source."""
    require(policy in {"fixed", "adaptive"})
    months, names = source["months"], source["regions"]
    require(source["id"] and source["task"] and len(source["receipts"]) == 2)
    require(type(region) is int and -1 <= region < len(names))
    n = len(months)
    require(0 < n <= 200 and n == len(source["totals"]) == len(source["values"]))
    dates = [date.fromisoformat(m+"-01") for m in months]
    require([d.isoformat()[:7] for d in dates] == months)
    require(all(a < b for a, b in zip(dates, dates[1:])))
    totals = [cents(v) for v in source["totals"]]
    rows = [[cents(x) for x in row] for row in source["values"]]
    require(all(len(row) == max(1, len(names)) and sum(row) == total
                for row, total in zip(rows, totals, strict=True)))
    values = totals if region < 0 else [row[region] for row in rows]
    report = dict(policy=policy, revision=source["id"], task=source["task"], region=region,
                  months=list(months), hits=[], trace=["scan"])

    def stop(reason):
        report["trace"].append("stop")
        report["status"] = reason
        return report

    if any((b.year-a.year)*12+b.month-a.month != 1 for a, b in zip(dates, dates[1:])):
        return stop("gap")
    if n < 6:
        return stop("short")

    changes = {i: values[i]-values[i-1] for i in range(1, n)}
    largest = max(map(abs, changes.values()))
    # Use exact fractions even for half-cent medians. Round the boundary up to a whole cent.
    movement = median([Fraction(abs(v)) for v in changes.values()])
    level = median([Fraction(abs(v)) for v in values])
    threshold = max(3*movement, level/10)
    cutoff = max(1, -(-threshold.numerator//threshold.denominator))
    report["cutoff"] = str(cutoff)
    for i, delta in changes.items():
        if (abs(delta) == largest if policy == "fixed" else abs(delta) >= cutoff):
            report["hits"].append(dict(index=i, delta=str(delta), echo=[]))
    if policy == "fixed":
        return stop("maximum")
    if not report["hits"]:
        return stop("quiet")

    # Match the same calendar transition one year apart, including a later counterexample.
    if any(i in changes for h in report["hits"] for i in (h["index"]-12, h["index"]+12)):
        report["trace"].append("annual")
        for h in report["hits"]:
            i = h["index"]
            x = changes[i]
            for j in (i-12, i+12):
                y = changes.get(j, 0)
                if x*y > 0 and 5*abs(x-y) <= max(abs(x), abs(y)):
                    h["echo"].append(j)

    remaining = [h for h in report["hits"] if not h["echo"]]
    if not remaining:
        return stop("repeat")
    if region < 0 and len(names) > 1:
        report["trace"].append("breakdown")
        for h in remaining:
            i = h["index"]
            parts = [a-b for a, b in zip(rows[i], rows[i-1], strict=True)]
            require(sum(parts) == changes[i])
            h["parts"] = list(map(str, parts))
    elif any(h["index"]+1 in changes for h in remaining):
        report["trace"].append("reversal")
        for h in remaining:
            i = h["index"]
            if i+1 in changes:
                h["next"] = str(changes[i+1])
                h["reversed"] = changes[i]*changes[i+1] < 0
    return stop("candidate")
