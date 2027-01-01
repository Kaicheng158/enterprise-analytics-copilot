"""Consented product summaries from a verified, full-scope operating import.

Keep the same project journal, expiry, decision log and CAS as the small daily
ledger. Only the worker sees raw rows. The keyed duplicate index and the
full-population fingerprints are private to this server-side document.
"""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json

from .weekly import display
from .weekly_journal import ROLLING_RULE as RULE, require

_WEEK = ("week", "through", "rows", "days", "items", "qty", "sales", "refunds", "net", "cost", "contribution")
_PRODUCT = ("week", "qty", "sales", "refunds", "net", "cost", "contribution", "days", "rowCount")


def projection(choices):
    """Bind the review to the same sheet and field choices, never just the column names."""
    spec = choices["chosen"]["products"]
    return hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _read(result, choices, now, *, single):
    """Read only the worker's verified summaries, never client-supplied totals."""
    require(choices.get("confirmed") is True and set(choices["chosen"]) == {"products"}, "rule")
    period = choices.get("period", "pair")
    require(period == "single" if single else period in ("recent", "pair"), "period")
    stats = result["report"]["summary"]["products"]
    index = result.get("rolling")
    # Cross-week ID collisions can only be detected during this consented
    # replay, not by previewing the third week on its own.
    if not index and result.get("gaps"):
        code = result["gaps"][0][2]
        require(code != "duplicate", "duplicate")
        require(code not in ("currency", "confirm"), "rule")
    require(index and len(stats["weeks"]) == (1 if single else 2), "coverage")
    weeks = [{key: week[key] for key in _WEEK} for week in stats["weeks"]]
    through = date.fromisoformat(choices["through"])
    require(through < datetime.fromtimestamp(now, timezone.utc).date(), "early")
    for i, week in enumerate(reversed(weeks)):
        end = through - timedelta(days=7*i)
        require(week["week"] == (end - timedelta(days=6)).isoformat()
                and week["through"] == end.isoformat(), "period")
        require(week["rows"] > 0, "coverage")
    roles = sorted(choices["chosen"]["products"]["mapping"])
    require(index["hasId"] == ("id" in roles) and stats["transactions"] == ("price" in roles)
            and (not stats["transactions"] or choices["basis"] == "net"), "rule")
    require(len(index["coverage"]) == len(weeks) and 1 <= len(index["watch"]) <= 3, "changed")
    observed = {(row["sku"], row["week"]): {key: row[key] for key in _PRODUCT}
                for row in index["watched"]}
    as_of = (through + timedelta(days=1)).isoformat() + "T00:00"
    return stats, weeks, roles, index, observed, as_of


def _reasons(weeks, coverage, metric, complete):
    reasons = []
    # Signed lines need whole-store coverage on all days. They do not imply
    # that every SKU sells daily. Daily ledgers also require explicit zeroes.
    if not complete or any(w["days"] != 7 or (metric == "contribution" and w["rows"] != 7*w["items"])
                           for w in weeks):
        reasons.append("coverage")
    if coverage[0] != coverage[1]:
        reasons.append("products")
    if any(w[metric] is None for w in weeks):
        reasons.append("missing")
    return reasons


def start(result, choices, digest, now):
    stats, weeks, roles, index, observed, as_of = _read(result, choices, now, single=False)
    require(bool(index["ids"]) == index["hasId"], "changed")
    tx = stats["transactions"]
    metric = "net" if tx else "contribution"
    reasons = _reasons(weeks, index["coverage"], metric, index["complete"])
    items, findings = [], []
    for sku in index["watch"]:
        pair = [observed.get((sku, week["week"])) for week in weeks]
        current = pair[1]
        require(current is not None, "changed")
        # A reversal on a signed transaction is a review signal, never proof of a loss.
        risk = (current["refunds"] > 0 if tx else
                current["contribution"] is not None and current["contribution"] < 0)
        findings.append(dict(product=sku, kind="risk" if risk else "watch"))
        items.append(dict(product=sku, weeks=pair))
    baseline = dict(start=weeks[0]["week"], end=weeks[1]["through"], asOf=as_of, zone="UTC",
                    currency=choices["currency"], basis=choices["basis"], rule=RULE,
                    transactions=tx, metric=metric, weeks=weeks, findings=findings, items=items,
                    revision=digest[:12], gaps=result["gaps"], gapCount=stats["gapCount"],
                    comparable=not reasons, reasons=reasons)
    if tx and stats.get("investigation"):
        baseline["investigation"] = stats["investigation"]
    return dict(baseline=baseline, source=digest, projection=projection(choices), roles=roles, reports=[], records=[],
                **{k: index[k] for k in ("ids", "watch", "coverage", "fingerprint", "hasId")})


def append_week(doc, result, choices, digest, now):
    """Compare adjacent weeks. Revisions append, and a replay never rolls back a correction."""
    base = doc["baseline"]
    require(base["rule"] == RULE and base["zone"] == "UTC"
            and all(base[k] == choices[k] for k in ("basis", "currency")), "rule")
    require(choices["through"] == (date.fromisoformat(base["end"]) + timedelta(days=7)).isoformat(), "period")
    stats, weeks, roles, index, observed, as_of = _read(result, choices, now, single=True)
    require(stats["transactions"] == base["transactions"] and roles == doc["roles"]
            and index["hasId"] == doc["hasId"], "rule")
    require(index["watch"] == doc["watch"], "changed")
    current = weeks[0]
    metric = base["metric"]
    reasons = _reasons([base["weeks"][1], current], [doc["coverage"][1], index["coverage"][0]],
                       metric, index["complete"])
    items = []
    for item in base["items"]:
        old = item["weeks"][1]
        new = observed.get((item["product"], current["week"]))
        change = None
        if not reasons and new and old[metric] is not None and new[metric] is not None:
            change = display(new[metric] - old[metric])
        items.append(dict(product=item["product"], weeks=[old, new], delta=change))
    # Include *all* groups in identity: correcting offsetting amounts outside
    # the watched set can leave both headline totals and watched SKUs unchanged.
    report = dict(nextStart=current["week"], nextEnd=current["through"], nextAsOf=as_of,
                  week=current, items=items, gaps=result["gaps"], gapCount=stats["gapCount"],
                  comparable=not reasons, reasons=reasons, digest=index["fingerprint"])
    if index.get("adjacent"):
        require(base["transactions"] and doc["source"] == digest and doc.get("projection") == projection(choices)
                and index["previous"] == base["weeks"][1], "changed")
        report["investigation"] = index["adjacent"]
    reports = doc["reports"]
    for number, previous in enumerate(reports, start=1):
        if all(previous[k] == v for k, v in report.items()):
            return doc, number if number < len(reports) else None
    require(len(reports) < 12, "full")
    report.update(revision=digest[:12], recordedAt=now)
    return dict(doc, reports=[*reports, report]), None
