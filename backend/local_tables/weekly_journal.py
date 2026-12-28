"""Opt-in weekly journal. Retain aggregates, keyed duplicate checks and separately consented actions."""

from datetime import date, datetime, timedelta
from decimal import Decimal
import hashlib
import hmac
import re
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .weekly import RULE, calendar, instant
from .reader import check

RETENTION = "summary-28d"
ROLLING_RULE = "rolling-v1"
FIELDS = {"product": 64, "owner": 32, "choice": 8, "reason": 160, "plan": 160,
          "target": 20, "action": 160, "date": 10, "proof": 64, "factors": 160}


def require(condition, code):
    if not condition:
        raise HTTPException(422, "weekly_" + code)


def elapsed(stamp, zone, now):
    require(instant(calendar(stamp, False, minute=True), ZoneInfo(zone)) <= now, "early")


def start(source, key, now):
    """Use only the report re-read under the signed source scope."""
    check(source["rule"] == RULE, "changed")
    elapsed(source["asOf"], source["zone"], now)
    day = date.fromisoformat(source["end"])
    check(1 <= (date.fromisoformat(source["asOf"][:10]) - day).days <= 7, "period")
    check(all(w["days"] == 7 for item in source["items"] for w in item["weeks"]), "coverage")
    summary = {k: source[k] for k in ("start", "end", "currency", "zone", "asOf", "basis",
                                      "rule", "revision", "findings")}
    summary["items"] = [{"product": i["product"], "weeks": i["weeks"]} for i in source["items"]]
    return dict(baseline=summary, source=source["sourceSHA256"], reports=[], records=[],
                ids=sorted(hmac.digest(key.encode(), row["values"][0].strip().encode(), "sha256").hex()
                           for row in source["records"]))


def comparable(doc):
    if doc["baseline"]["rule"] != RULE:
        raise HTTPException(409, "weekly_rule")
    return doc["baseline"]


def next_options(doc, opts, key, now):
    baseline = comparable(doc)
    require(all(opts[k] == baseline[k] for k in ("basis", "currency", "zone", "rule")), "rule")
    elapsed(opts["nextAsOf"], baseline["zone"], now)
    return dict(basis=baseline["basis"], zone=baseline["zone"], currency=baseline["currency"],
                asOf=baseline["asOf"], end=baseline["end"], nextAsOf=opts["nextAsOf"],
                products=[i["product"] for i in baseline["items"]], ids=doc["ids"], id_key=key)


def delta(a, b):
    if a is not None and b is not None:
        return format(Decimal(b) - Decimal(a), ".2f")


def append_week(doc, next_week, data, now):
    base = comparable(doc)
    digest = hashlib.sha256(data).hexdigest()
    items = []
    for item in base["items"]:
        name = item["product"]
        old, new = item["weeks"][1], next_week["weeks"][name]
        items.append(dict(product=name, weeks=[old, new],
                          delta=delta(old["contribution"], new["contribution"])))
    gaps = next_week.get("nextGaps", [])
    reports = doc["reports"]
    for number, previous in enumerate(reports, start=1):
        # The same bytes can yield corrected amounts or missing-cell locations
        # after remapping. Compare the verified result, not just the source.
        if items == previous["items"] and gaps == previous["nextGaps"]:
            return doc, number if number < len(reports) else None
    require(len(reports) < 12, "full")
    report = {k: next_week[k] for k in ("nextStart", "nextEnd", "nextAsOf")}
    report.update(items=items, revision=digest[:12], digest=digest, nextGaps=gaps, recordedAt=now)
    return dict(doc, reports=[*reports, report]), None


def append_record(doc, values, now):
    rolling = doc["baseline"]["rule"] == ROLLING_RULE
    base = doc["baseline"] if rolling else comparable(doc)
    limits = dict(FIELDS, product=80) if rolling else FIELDS
    require(all(type(values[k]) is str and len(values[k]) <= n and values[k].isprintable()
                for k, n in limits.items()), "decision")
    record = {k: values[k].strip() for k in FIELDS}
    product, choice, target = record["product"], record["choice"], record["target"]
    require(any(f["product"] == product for f in base["findings"]) and record["owner"]
            and record["reason"] and choice in {"accept", "modify", "defer", "reject"}
            and (choice == "modify") == bool(record["plan"]), "decision")
    if target:
        require(re.fullmatch(r"-?[0-9]{1,16}(?:\.[0-9]{1,2})?", target), "decision")
        record["target"] = format(Decimal(target), ".2f")
    if any(record[k] for k in ("action", "date", "proof", "factors")):
        require(choice in {"accept", "modify"} and record["action"] and record["proof"], "execution")
        require(record["factors"], "factors")
        try:
            when = date.fromisoformat(record["date"])
        except ValueError:
            raise HTTPException(422, "weekly_execution") from None
        require(when.isoformat() == record["date"] and base["asOf"][:10] <= record["date"]
                and when <= date.fromisoformat(base["end"]) + timedelta(days=7)
                and when <= datetime.fromtimestamp(now, ZoneInfo(base["zone"])).date(), "execution")
    history = doc["records"]
    last = next((r for r in reversed(history) if r["product"] == product), None)
    if last and all(last[k] == record[k] for k in FIELDS):
        return doc
    require(len(history) < 60, "full")
    record.update(recordedAt=now, afterReport=bool(doc["reports"]))
    return dict(doc, records=[*history, record])


def public(version, expires, doc, now):
    view = dict(version=version, expires=expires, baseline=None, reports=[], records=[])
    if not doc:
        return view
    if doc["baseline"]["rule"] not in (RULE, ROLLING_RULE):
        return dict(view, incompatible=True)
    base = view["baseline"] = doc["baseline"]
    rolling = base["rule"] == ROLLING_RULE
    reports = view["reports"] = [{k: v for k, v in r.items() if k != "digest"} for r in doc["reports"]]
    due = date.fromisoformat(base["end"]) + timedelta(days=8)
    ready = datetime.fromtimestamp(now, ZoneInfo(base["zone"])).date() >= due
    latest = {r["product"]: r for r in doc["records"]}
    by_product = {i["product"]: i for i in reports[-1]["items"]} if reports else {}
    for record in doc["records"]:
        # A backdated action date cannot turn a retrospectively entered target
        # into a prospective one. Compare the server clock in the business zone.
        late = datetime.fromtimestamp(record["recordedAt"], ZoneInfo(base["zone"])).date() >= due
        row = dict(record, late=late, reviewOn=due.isoformat(), status="unexecuted", delta=None, met=None)
        item = by_product.get(record["product"])
        if latest[record["product"]] is not record:
            row["status"] = "superseded"
        elif record["action"]:
            if not ready or not reports:
                row["status"] = "pending"
            elif not item or item["delta"] is None:
                row["status"] = "insufficient"
            else:
                row.update(status="observed", delta=item["delta"])
                if record["target"] and not late and not record["afterReport"]:
                    current = item["weeks"][1]
                    amount = (Decimal(current[base["metric"]]) / 100 if rolling
                              else Decimal(current["contribution"]))
                    row["met"] = amount >= Decimal(record["target"])
        view["records"].append(row)
    return view
