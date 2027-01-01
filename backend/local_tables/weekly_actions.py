"""Opt-in review for findings from a single signed, synthetic weekly schedule.

The clock, values and review period come exclusively from the project schedule.
No action or review is a delivery intent. No free-form notes leave the viewer.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from . import weekly

OPS = ("track", "execute", "forget")
FACTORS = ("unknown", "promotion", "price", "supply", "returns")


def require(ok, status=409):
    if not ok:
        raise HTTPException(status, "weekly_changed" if status == 409 else "weekly_confirm")


def validate(op, params):
    fields = {"version", "product", "end", "confirmed"}
    if op == "execute":
        fields.add("factor")
        require(params.get("factor") in FACTORS, 422)
    require(set(params) == fields and params["confirmed"] is True
            and type(params["product"]) is str and 0 < len(params["product"]) <= 64
            and type(params["end"]) is str and len(params["end"]) == 10, 422)


def change(doc, op, params, now, scheduled_at):
    """Caller holds the project lock and checked the current version and grant."""
    items = doc.setdefault("actions", [])
    product, end = params["product"], params["end"]
    existing = next((x for x in items if (x["product"], x["end"]) == (product, end)), None)
    if op == "forget":
        require(existing)
        items.remove(existing)
        if not any(x["reviewEnd"] == existing["reviewEnd"] for x in items):
            doc["messages"] = [m for m in doc["messages"]
                               if (m["kind"], m["end"]) != ("review", existing["reviewEnd"])]
        return
    require(doc["enabled"] and doc["mode"] == "postgres" and not doc["lastIssue"] and doc["reports"])
    latest = doc["reports"][0]
    today = datetime.fromtimestamp(now, ZoneInfo(doc["zone"])).date()
    sunday = today - timedelta(days=today.weekday()+1)
    require(sunday.isoformat() == latest["end"] == end and latest["rule"] == weekly.RULE
            and latest["currency"] == "AUD")
    finding = next((f for f in latest["findings"] if f["product"] == product), None)
    require(finding)
    # An explicit execution is a separate event. Never infer execution from enrollment.
    if op == "execute":
        require(existing and existing["baseline"] == finding and not existing["execution"]
                and existing["status"] == "pending" and now >= existing["created"])
        existing.update(execution={"at": now, "factor": params["factor"]})
        return
    require(op == "track" and not existing and len(items) < 15)
    # A review needs the *next* week to close first. Even a Sunday
    # appointment on the last day of the review week would be too early.
    review_sunday = sunday + timedelta(days=7)
    review_day = review_sunday + timedelta(days=1 + doc["weekday"])
    require(scheduled_at(review_day, doc["zone"], doc["time"]) < doc["expires"])
    items.insert(0, dict(product=product, end=end, created=now, baseline=finding.copy(),
                         reviewEnd=review_sunday.isoformat(),
                         rule=weekly.RULE, currency=latest["currency"], execution=None,
                         status="pending", observed=None, delta=None))


def due(doc, key):
    return {x["product"] for x in doc.get("actions", ()) if x["reviewEnd"] == key}


def check_baselines(doc, report):
    # An in-week correction must not silently replace the agreed finding.
    for item in doc.get("actions", ()):
        if item["end"] == report["end"] and item["baseline"] not in report["findings"]:
            item.update(status="changed", delta=None)


def review(doc, key, evidence, now, message):
    """Never treat a vanished alert, missed period or restatement as a gain.

    The first complete matched observation remains stored after a revision.
    Withdraw its verdict and change on inconsistent rechecks.
    """
    for item in doc.get("actions", ()):
        if item["reviewEnd"] > key:
            continue
        if item["reviewEnd"] < key:
            if item["status"] in ("pending", "insufficient"):
                item["status"] = "missed"
                message(doc, "review", item["reviewEnd"], now)
            continue
        message(doc, "review", key, now)
        if item["status"] in ("changed", "missed"):
            continue
        pair = evidence.get(item["product"])
        if pair is None:
            if item["observed"] is None:
                item["status"] = "insufficient"
            continue
        previous, current = pair
        base = item["baseline"]
        if (item["rule"] != weekly.RULE or item["currency"] != "AUD"
                or any(previous[k] != base[k] for k in ("units", "contribution"))
                or (item["observed"] is not None and current != item["observed"])):
            item.update(status="changed", delta=None)
        elif item["observed"] is None:
            change = weekly.cents(current["contribution"], signed=True) - weekly.cents(
                base["contribution"], signed=True)
            item.update(status="observed", observed=current, delta=weekly.display(change))
