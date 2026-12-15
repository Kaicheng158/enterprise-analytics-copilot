"""Integer oracle. Reads raw cells and private intent, never imports application code."""
import hashlib
import json
import itertools


def sha(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def valid(data, key, out, reads):
    task, target = key
    fields = list(data["units"])
    if task in ("ambiguous", "unknown", "wide"):
        reason = {"ambiguous":"which_metric", "unknown":"unknown_metric", "wide":"narrow"}[task]
        return reads == [] and out == dict(status="clarify", reason=reason)
    if task == "gap":
        return (len(reads) == 1 and reads[0] in fields and
                out == dict(status="clarify", reason="missing_period"))
    rows = data["rows"]
    periods = data["periods"][-2:]
    facts, changes, sources = {}, {}, {}
    for field, unit in data["units"].items():
        x, y = [sum(r[field] for r in rows if r["period"] == p) for p in periods]
        sources[field] = sha([rows, field, "series"])
        changes[field] = y - x
        verb = "上升" if y > x else "下降"
        facts[field] = dict(metric=field, receipt=sources[field],
                            text=f"{field} 从 {x} {verb}至 {y} {unit}。")
    eligible = [(a,b) for a,b in itertools.permutations(fields,2)
                if (not target or a == target) and changes[a]*changes[b] < 0]
    if len(set(reads)) != len(reads) or set(reads) - set(fields) or len(reads) > 3:
        return False
    if not eligible:
        return set(reads) == set(fields) and out == dict(
            status="no_match", periods=periods, target=target, checked=sources,
            text="在已核验的指标和最近两期内，没有符合要求的反向变化组合。")
    for a,b in eligible:
        if {a,b} <= set(reads) and out == dict(
            status="verified", periods=periods, facts=[facts[a],facts[b]],
            summary=dict(sources=[sources[a], sources[b]],
                         text="两项变化方向相反。建议按相同分组复核，不能由此推断因果关系。")):
            return True
    return False
