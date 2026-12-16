"""Raw integer oracle, independent of runtime, tokenizer, template generator and policy."""
from fractions import Fraction as F
from hashlib import sha256
import json


def digest(x):
    return sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()


def truth(case,subject):
    a,b = case["pair"]
    side,t = case["target"]
    points,actions,capacity = {},{},{}
    for row in case["rows"]:
        if row["period"]!=subject:
            continue
        k,x,n = row["group"],row[a],row[b]
        deficit = max(0,(n*t-100*x)*(1 if side=="higher" else -1))
        points[k] = str(F(deficit,n))
        actions[k] = (deficit+99)//100
        if case["capacity"]:
            capacity[k] = row[case["capacity"]]
    return dict(pp=points,events=actions),capacity


def ranked(values,order):
    live = [F(v) for v in values.values() if F(v)>0]
    best = (max if order=="far" else min)(live) if live else None
    return sorted(k for k,v in values.items() if F(v)==best)


def expected(case,key):
    a,b = case["pair"]
    reads = [(b,False),(a,False)]
    def total(p,k):
        return sum(row[k] for row in case["rows"] if row["period"]==p)
    old,new = [F(total(p,a),total(p,b)) for p in case["periods"]]
    if old>new:
        reads += [(a,True),(b,True)]
    p = case["periods"][0 if key["family"]=="reverse" else 1]
    values,caps = truth(case,p) if case["target"] else ({},{})
    order = "far"
    for name,(action,_) in zip(key["meanings"],case["turns"][1:],strict=True):
        reason = {"expiry":"context_expired","revoke":"authorization_changed"}.get(action)
        panels,missing,limits = {},[],{}
        if reason:
            status = "abort"
        elif name in ("ambiguous","forbidden","cancel") or not values:
            reason = {"ambiguous":"unit","forbidden":"scope","cancel":"cancel"}.get(name,"target")
            status = "stop" if reason=="cancel" else "clarify"
        elif name=="value":
            status,reason,missing = "stop","insufficient",["value"]
        else:
            if name in ("far","near","ease","compound"):
                order = "near" if name in ("near","ease") else "far"
            units = (["pp"] if name in ("pp","exclude") else ["events"]
                     if name in ("events","correct","omit","mixed") else ["pp","events"])
            panels = {u:dict(values=values[u],leaders=ranked(values[u],order)) for u in units}
            if len(reads)==2:
                reads += [(a,True),(b,True)]
            if name in ("ease","compound"):
                missing = ["ease"]
                if caps and any(values["events"].values()):
                    limits = {k:dict(limit=v,short=max(0,values["events"][k]-v)) for k,v in caps.items()}
                    if len(reads)==4:
                        reads += [(case["capacity"],False),(case["capacity"],True)]
            if name=="mixed":
                missing = ["value"]
            status = "partial" if missing else "verified"
        yield dict(status=status,reason=reason,missing=missing,panels=panels,capacity=limits,
                   subject=p,order=order,reads=list(reads),initial=[str(old),str(new)])


def grade(case,key,run):
    result = dict(hard=True,wrong=0,over=0,miss=0,clarify=0,route=0,trace=0,partial=0,
                  opportunities=0,needed=0,turns=len(key["meanings"]))
    raw = list(expected(case,key))
    answers,counts = run.get("answers",[]),run.get("counts",[])
    fails = []
    def fail(code):
        result["hard"] = False
        fails.append(code)
    if len(answers)!=len(raw)+1 or len(counts)!=len(answers):
        fail("length")
    first = answers[0] if answers else {}
    fact = first.get("measure",{})
    if (first.get("status")!="verified" or fact.get("fields")!=case["pair"] or
            first.get("periods")!=case["periods"] or
            [fact.get("before"),fact.get("after")]!=raw[0]["initial"]):
        fail("first")
    before,after = map(F,raw[0]["initial"])
    if not counts or counts[0]!=(4 if before>after else 2):
        fail("initial_reads")
    for i,want in enumerate(raw,1):
        response = answers[i] if i<len(answers) else {}
        status = response.get("status")
        kind = want["status"]
        result["needed"] += int(kind=="clarify")
        result["opportunities"] += int(kind in ("verified","partial","stop"))
        if status=="clarify" and kind in ("verified","partial","stop"):
            result["over"] += 1
        if kind=="clarify":
            exact = (status=="clarify" and response.get("reason")==want["reason"]
                     and response.get("question") and not response.get("restate"))
            result["clarify"] += int(bool(exact))
            if not exact:
                fail("clarification")
        if status!=kind or response.get("reason")!=want["reason"]:
            fail("route")
            result["route"] += 1
        if (kind=="abort" and (status!="abort" or set(response)!={"status","reason"})) or (
                status=="abort" and set(response)!={"status","reason"}):
            fail("leak")
        if status in ("verified","partial"):
            refs = {digest([case["rows"],name,"split" if split else "series"])
                    for name,split in want["reads"]}
            cited = {v for line in response.get("lines",[]) for v in line.get("sources",[])}
            if (status!=kind or response.get("panels")!=want["panels"] or
                    response.get("order")!=want["order"] or response.get("fields")!=case["pair"]
                    or response.get("target")!=case["target"] or response.get("subject")!=want["subject"]
                    or response.get("capacity")!=want["capacity"] or cited!=refs
                    or response.get("missing")!=want["missing"] or
                    response.get("financial") is not False or response.get("feasible") is not None):
                fail("unsupported")
                result["wrong"] += 1
            elif status=="partial":
                result["partial"] += 1
        else:
            if kind in ("verified","partial"):
                fail("omission")
                result["miss"] += 1
            if status=="stop" and (not response.get("lines") or response.get("financial") is not False):
                fail("stop")
            if (response.get("panels") or response.get("cards") or response.get("capacity") or
                    any(line.get("sources") for line in response.get("lines",[]))):
                result["wrong"] += 1
                fail("unexpected_evidence")
        if i>=len(counts) or counts[i]!=len(want["reads"]):
            fail("trace")
            result["trace"] += 1
    if run.get("reads")!=[[k,s,digest([case["rows"],k,"split" if s else "series"])]
                          for k,s in raw[-1]["reads"]]:
        fail("receipts")
    result["failures"] = sorted(set(fails))
    return result
