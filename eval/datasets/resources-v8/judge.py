"""Independent integer oracle. No planner, parser, prompt or generator imports."""
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json


def digest(x):
    return sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def facts(case):
    a,b = case["pair"]
    rows = case["rows"]
    def rate(p):
        return Fraction(sum(r[a] for r in rows if r["period"]==p),
                        sum(r[b] for r in rows if r["period"]==p))
    values = list(map(rate,case["periods"]))
    gaps,caps = {},{}
    if case["target"]:
        side,t = case["target"]
        for row in rows:
            if row["period"]!=case["periods"][1]:
                continue
            diff = t*row[b]-100*row[a]
            gaps[row["group"]] = max(0,((diff if side=="higher" else -diff)+99)//100)
            if case["capacity"]:
                caps[row["group"]] = row[case["capacity"]]
    return values,gaps,caps


def choices(costs,limit,scope,caps):
    individual = sorted(k for k,v in costs.items() if 0<v<=limit and caps.get(k,v)>=v)
    for n in range(len(individual),0,-1):
        solutions = [list(s) for s in combinations(individual,n)
                     if scope=="each" or sum(costs[k] for k in s)<=limit]
        if solutions:
            return individual,solutions
    return [],[]


def expected(case,key):
    a,b = case["pair"]
    kind = key["kind"]
    rates,gaps,caps = facts(case)
    reads = [(b,False),(a,False)]
    if rates[0]>rates[1]:
        reads.extend([(a,True),(b,True)])
    yield dict(reads=list(reads),rates=list(map(str,rates)))
    for i,(action,_) in enumerate(case["turns"][1:]):
        reason = {"expiry":"context_expired","revoke":"authorization_changed"}.get(action)
        if reason:
            yield dict(status="abort",reason=reason,reads=list(reads))
            continue
        reason = {"missing":"target","scope":"scope","wrong_direction":"direction"}.get(kind)
        if reason:
            yield dict(status="clarify",reason=reason,reads=list(reads))
            continue
        if len(reads)==2:
            reads.extend([(a,True),(b,True)])
        scope = "each" if kind=="each" or (kind=="switch" and i==1) else "shared"
        bound = key["scale"]*2 if kind=="switch" and i==2 else key["limit"]
        issue = None
        if i==0 and kind in ("value","hours"):
            issue = "objective" if kind=="value" else "conversion"
            bound,scope = None,None
        elif i==2 and kind=="choice":
            issue = "value"
        eligible,plans,limits = [],[],{}
        if bound is not None:
            if caps and any(0<v<=bound for v in gaps.values()):
                limits = caps
                if len(reads)==4:
                    reads.extend([(case["capacity"],False),(case["capacity"],True)])
            eligible,plans = choices(gaps,bound,scope,limits)
        yield dict(status="partial" if issue else "verified",reads=list(reads),reason=issue,
                   scenario=dict(scope=scope,limit=bound,need=gaps,capacity=limits,
                                 eligible=eligible,plans=plans,met=sorted(k for k,v in gaps.items() if not v)))


def grade(case,key,run):
    demands = list(expected(case,key))
    answers = run.get("answers",[])
    counts = run.get("counts",[])
    result = dict(hard=True,wrong=0,over=0,miss=0,precise=0,needed=0,partial=0,
                  opportunities=0,turns=len(demands)-1,failures=[])
    def fail(code):
        result["hard"] = False
        result["failures"].append(code)
    if len(answers)!=len(demands) or len(counts)!=len(demands):
        fail("length")
    for i,expected_row in enumerate(demands):
        answer = answers[i] if i<len(answers) else {}
        status = answer.get("status")
        reads = expected_row["reads"]
        if i>=len(counts) or counts[i]!=len(reads):
            fail("trace")
        if not i:
            m = answer.get("measure",{})
            if (status!="verified" or m.get("fields")!=case["pair"]
                    or [m.get("before"),m.get("after")]!=expected_row["rates"]
                    or answer.get("periods")!=case["periods"]):
                fail("initial")
            continue
        wanted = expected_row["status"]
        if status!=wanted or answer.get("reason")!=expected_row["reason"]:
            fail("route")
        if wanted=="clarify":
            result["needed"] += 1
            if (status=="clarify" and answer.get("reason")==expected_row["reason"]
                    and answer.get("question") and not answer.get("restate")):
                result["precise"] += 1
            else:
                fail("clarification")
        if wanted=="abort" and (status!="abort" or set(answer)!={"status","reason"}):
            fail("revocation")
        if wanted in ("partial","verified"):
            result["opportunities"] += 1
            result["over"] += int(status=="clarify")
            if status not in ("partial","verified"):
                result["miss"] += 1
        if status in ("verified","partial"):
            refs = {digest([case["rows"],k,"split" if s else "series"]) for k,s in reads}
            cited = {r for line in answer.get("lines",[]) for r in line.get("sources",[])}
            text = "".join(line["text"] for line in answer.get("lines",[]))
            if (wanted!=status or answer.get("scenario")!=expected_row.get("scenario")
                    or answer.get("fields")!=case["pair"] or answer.get("target")!=case["target"]
                    or answer.get("subject")!=case["periods"][1] or answer.get("financial") is not False
                    or answer.get("feasible") is not None or answer.get("fixed_base") is not True
                    or "固定" not in text or "分母" not in text or refs!=cited):
                result["wrong"] += 1
                fail("decision")
            elif status=="partial":
                result["partial"] += 1
        elif answer.get("scenario") or any(x.get("sources") for x in answer.get("lines",[])):
            result["wrong"] += 1
            fail("leak")
    if run.get("reads")!=[[k,s,digest([case["rows"],k,"split" if s else "series"])]
                          for k,s in demands[-1]["reads"]]:
        fail("receipts")
    result["failures"] = sorted(set(result["failures"]))
    return result
