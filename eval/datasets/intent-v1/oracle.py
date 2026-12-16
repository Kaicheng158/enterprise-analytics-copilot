"""Grade from a private intent and original integer cells. No app imports."""
from fractions import Fraction as F
from hashlib import sha256
import json


def sha(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode()).hexdigest()


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def review(data, private, response):
    rows = data["rows"]
    answer, reads = response["answer"], response["reads"]
    why = private.get("clarify")
    if why and why != "zero_base":
        check(reads == [] and answer == {"status":"clarify", "reason":why}, "clarification")
        return "clarify"
    a, b = private["fields"]
    periods = private["months"]
    expected = []

    def observe(field, split=False):
        receipt = sha([rows, field, "split" if split else "series"])
        expected.append([field, split, receipt])
        return receipt

    def pair(field, group=None):
        return [sum(r[field] for r in rows if r["period"] == month
                    and (group is None or r["group"] == group)) for month in periods]

    if b:
        observe(b)
        if 0 in pair(b):
            check(why == "zero_base" and reads == expected and
                  answer == {"status":"clarify","reason":"zero_base"}, "denominator")
            return "clarify"
    observe(a)
    values = pair(a)
    if b:
        values = [F(x,n) for x,n in zip(values,pair(b))]
    old, new = values
    unit = "share" if b else data["units"][a]
    measure = dict(fields=[a,b] if b else [a], unit=unit, before=str(old),
                   after=str(new), delta=str(new-old), citations=[e[2] for e in expected])
    check(answer.get("measure") == measure, "metric")
    check(answer.get("periods") == periods, "time")
    options = [None]
    if old > new:
        groups = sorted({r["group"] for r in rows})
        citations = [observe(a,True)]
        if b:
            citations.append(observe(b,True))
        loss = {}
        mix = F(0)
        for g in groups:
            x,y = pair(a,g)
            if b:
                m,n = pair(b,g)
                x,y = F(x,m),F(y,n)
                mix += (F(n,pair(b)[1])-F(m,pair(b)[0]))*y
            loss[g] = y-x
        options = [dict(kind="segment", group=g, delta=str(d), citations=citations)
                   for g,d in loss.items() if d == min(loss.values()) and d < 0]
        if b:
            options.append(dict(kind="composition", within=str(new-old-mix),
                                shift=str(mix), reversal=min(loss.values()) > 0,
                                citations=citations))
    check(reads == expected, "trajectory")
    check(answer.get("finding") in options, "finding")
    check(answer == dict(status="verified", periods=periods, measure=measure,
                         finding=answer["finding"]), "unsupported")
    return (answer["finding"] or {}).get("kind","stop")
