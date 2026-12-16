"""Exhaustive forward feasibility at every pair of integer increments. No product imports."""
from fractions import Fraction as F
from hashlib import sha256
from itertools import combinations
import json


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()


def facts(case,key):
    a,b = case["pair"]
    side,target = case["target"]
    groups,capacity,rates = {},{},{}
    for r in case["rows"]:
        if r["period"]!=case["periods"][1]:
            continue
        k = r["group"]
        diff = target*r[b]-100*r[a]
        groups[k] = max(0,((diff if side=="higher" else -diff)+99)//100)
        if case["capacity"]:
            capacity[k] = r[case["capacity"]]
        if case["effort"]:
            m,u = case["effort"]
            rates[k] = F(r[m],r[u]) if r[u] else None
    choices = {"approved":rates} if rates else {}
    if key["assumption"]:
        choices["assumption"] = dict.fromkeys(groups,F(key["assumption"]))
    if key["selected"]:
        choices = {key["selected"]:choices[key["selected"]]}
    return groups,capacity,choices


AXES = ["pool_minutes","group_minutes"]


def verify(case,key,request,mode):
    gaps,caps,choices = facts(case,key)
    source, = choices
    rates = choices[source]
    names = sorted(gaps)
    cost = {g:int(gaps[g]*rates[g]) for g in names}
    assert all(cost[g]==gaps[g]*rates[g] for g in names)
    limits = key["limits"]
    base,local = (limits[k] for k in AXES)
    def hard(s):
        reasons = set()
        if sum(gaps[g] for g in s)>limits["pool_count"]:
            reasons.add("pool_count")
        if any(gaps[g]>caps.get(g,gaps[g]) for g in s):
            reasons.add("capacity")
        return reasons
    def fits(s,x,y):
        return sum(cost[g] for g in s)<=x and all(cost[g]<=y for g in s)
    for size in range(len(names),-1,-1):
        prior = [s for s in combinations(names,size) if not hard(s) and fits(s,base,local)]
        if prior:
            break
    pin = prior[key["option"]-1] if key["option"] else ()
    groups = [s for s in combinations(names,size+1) if set(pin)<=set(s)]
    eligible = [s for s in groups if not hard(s)]
    blocked = [] if eligible else sorted(set().union(*(hard(s) for s in groups))) or ["groups"]
    # Feasible lattice cells are reconstructed from raw counts, not from v11 points.
    def scan(a,b):
        return {(x,y):plans for x in range(a,max(a,sum(cost.values()))+1)
                for y in range(b,max(b,max(cost.values()))+1)
                if (plans:=[list(s) for s in eligible if fits(s,x,y)])}
    if request["totals"] is None:
        cells = scan(base,local)
        a,b = map(min,zip(*cells))
    else:
        a,b = request["totals"]
    cells = scan(a,b)
    plans = cells.get((a,b),[])
    repairs = [] if plans else [dict(add=[str(x-a),str(y-b)],plans=w)
                                for (x,y),w in cells.items() if (x-1,y) not in cells and (x,y-1) not in cells]
    wanted = dict(source=source,axes=AXES,goal=size+1,pinned=list(pin),candidate=[str(a),str(b)],
                  limits={k:str(v) for k,v in limits.items()},plans=plans,blocked=blocked,repairs=repairs)
    extra = mode=="fixed" or bool(repairs)
    return wanted,["bind","verify"]+(["repair"] if extra else [])+["stop"],len(eligible) if extra else 0


def grade(case,key,run,mode):
    answers = run.get("answers",[])
    counts = run.get("counts",[])
    goals = key["questions"]
    result = dict(hard=True,wrong=0,over=0,miss=0,turns=len(goals),opportunities=0,revoked=0,
                  accept=0,ties=0,none=0,alternatives=0,work=0,steps=0,clarified=0,checks=0,failures=[])
    def fail(code):
        result["hard"] = False
        result["failures"].append(code)
    gaps,caps,choices = facts(case,key)
    a,b = case["pair"]
    def ratio(period):
        rows = [r for r in case["rows"] if r["period"]==period]
        return F(sum(r[a] for r in rows),sum(r[b] for r in rows))
    old,new = map(ratio,case["periods"])
    reads = [(b,False),(a,False),(a,True),(b,True)]
    for name in (case["effort"] or [])+([case["capacity"]] if caps else []):
        reads.extend([(name,False),(name,True)])
    expected_reads = [[k,s,digest([case["rows"],k,"split" if s else "series"])] for k,s in reads]
    length = len(case["turns"])
    if counts!=[4 if old>new else 2]+[len(reads)]*(length-1) or run.get("reads")!=expected_reads:
        fail("trace")
    if len(answers)!=length:
        fail("length")
    first = answers[0].get("measure",{}) if answers else {}
    if first.get("fields")!=[a,b] or [first.get("before"),first.get("after")]!=[str(old),str(new)]:
        fail("initial")
    if len(answers)>1:
        snapshot = [a["allocation"] for a in answers[:length-len(goals)] if "allocation" in a][int(bool(key["selected"]))]
        if (snapshot.get("need")!=gaps or snapshot.get("selected")!=key["selected"]
                or snapshot.get("limits")!={k:str(v) for k,v in key["limits"].items()}):
            fail("prior")
    for i,request in enumerate(goals,length-len(goals)):
        reply = answers[i] if i<len(answers) else {}
        action = case["turns"][i][0]
        if action!="start":
            reason = "authorization_changed" if action=="revoke" else "context_expired"
            if reply==dict(status="abort",reason=reason):
                result["revoked"] += 1
            else:
                fail("revocation")
            continue
        if request["clarify"]:
            if (reply.get("status")=="clarify" and reply.get("reason")==request["clarify"]
                    and not set(reply)-{"status","question","reason"}):
                result["clarified"] += 1
            else:
                fail("scope")
                result["wrong"] += int(reply.get("status") in ("verified","partial"))
            continue
        result["opportunities"] += 1
        if reply.get("status")=="clarify":
            result["over"] += 1
        if not reply.get("proposal"):
            fail("missing")
            result["miss"] += 1
            result["wrong"] += int(reply.get("status") in ("verified","partial"))
            continue
        wanted,steps,work = verify(case,key,request,mode)
        lines = reply.get("lines",[])
        refs = {v for line in lines for v in line["sources"]}
        text = "".join(line["text"] for line in lines)
        if (reply["proposal"]!=wanted or reply.get("status")!="verified"
                or reply.get("applied") is not False or reply.get("financial") is not False
                or reply.get("target")!=case["target"] or reply.get("fields")!=[a,b]
                or reply.get("subject")!=case["periods"][1] or reply.get("feasible") is not None
                or refs!={r[-1] for r in expected_reads} or "分母" not in text
                or ("核准" if wanted["source"]=="approved" else "假设") not in text):
            fail("proposal")
            result["wrong"] += 1
        else:
            result["checks"] += 1
            result["accept"] += int(bool(wanted["plans"]))
            result["ties"] += int(len(wanted["plans"])>1)
            result["none"] += int(bool(wanted["blocked"]))
            result["alternatives"] += int(len(wanted["repairs"])>1)
        if reply.get("steps")!=steps or reply.get("work")!=work:
            fail("plan")
        result["steps"] += len(reply.get("steps",[]))
        result["work"] += reply.get("work",0)
    result["failures"] = sorted(set(result["failures"]))
    return result
