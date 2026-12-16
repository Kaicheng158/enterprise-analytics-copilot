"""Independent forward perturbations and exact boundary witnesses. No product imports."""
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
    gaps,caps,sources = facts(case,key)
    source, = sources
    names = sorted(gaps)
    cost = {g:gaps[g]*sources[source][g] for g in names}
    limits = key["limits"]
    def hard(s):
        return sum(gaps[g] for g in s)>limits["pool_count"] or any(gaps[g]>caps.get(g,gaps[g]) for g in s)
    for size in range(len(names),-1,-1):
        prior = [s for s in combinations(names,size) if not hard(s)
                 and sum(cost[g] for g in s)<=limits["pool_minutes"]
                 and all(cost[g]<=limits["group_minutes"] for g in s)]
        if prior:
            break
    pin = prior[0] if key["pin"] else ()
    axis,pct = request["axis"],F(request["percent"])
    sets = [s for s in combinations(names,size+1) if set(pin)<=set(s)]
    base = list(map(F,key["totals"]))
    def budgets(p):
        return [x*(100+p)/100 if axis==k else x for k,x in zip(AXES,base)]
    rows = []
    for s in sets:
        if hard(s):
            continue
        def duration(p):
            return [cost[g]*(100+p)/100 if axis=="demand" else cost[g] for g in s]
        def violations(p):
            times = duration(p)
            total,each = budgets(p)
            return (["pool_minutes"] if sum(times)>total else [])+(["group_minutes"] if any(t>each for t in times) else [])
        before = not violations(F(0))
        bad = violations(pct)
        if not before and bad:
            continue
        # Inspect each possible exact equality and test both sides by forward substitution.
        pairs = [(sum(duration(0)),base[0],"pool_minutes")]+[(cost[g],base[1],"group_minutes") for g in s]
        edges = {(100*(bound/used-1) if axis=="demand" else 100*(used/bound-1))
                 for used,bound,k in pairs if axis in ("demand",k)}
        edge, = [p for p in edges if not violations(p)]
        eps = F(1,10**8)*(1 if axis=="demand" else -1)
        assert not violations(edge-eps) and violations(edge+eps)
        values = duration(pct)
        rows.append(dict(groups=list(s),before=before,after=not bad,violations=bad,
                         usage=[str(sum(values)),str(max(values))],threshold=str(edge),
                         bottleneck=violations(edge+eps)))
    old = [r["groups"] for r in rows if r["before"]]
    answer = dict(source=source,axis=axis,percent=str(pct),interval=request["interval"],
                  candidate=list(map(str,base)),tested=list(map(str,budgets(pct))),
                  goal=size+1,pinned=list(pin),rows=rows)
    reuse = mode=="candidate" and (pct>=0 if axis=="demand" else pct<=0)
    return answer,old,["bind","reuse" if reuse else "enumerate","stress","stop"],len(old) if reuse else len(sets)


def grade(case,key,run,mode):
    answers = run.get("answers",[])
    counts = run.get("counts",[])
    goals = key["questions"]
    result = dict(hard=True,wrong=0,over=0,miss=0,turns=len(goals),opportunities=0,revoked=0,
                  lost=0,gained=0,equal=0,tied=0,restored=0,work=0,steps=0,clarified=0,checks=0,failures=[])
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
    prior = answers[length-len(goals)-1] if len(answers)==length else {}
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
        if request["axis"]=="restore":
            if prior.get("proposal") and prior==reply:
                result["restored"] += 1
            else:
                fail("restore")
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
        if not reply.get("sensitivity"):
            fail("missing")
            result["miss"] += 1
            result["wrong"] += int(reply.get("status") in ("verified","partial"))
            continue
        wanted,old,steps,work = verify(case,key,request,mode)
        lines = reply.get("lines",[])
        refs = {v for line in lines for v in line["sources"]}
        text = "".join(line["text"] for line in lines)
        snapshot = prior.get("proposal",{})
        if (snapshot.get("plans")!=old or snapshot.get("candidate")!=wanted["candidate"]
                or snapshot.get("source")!=wanted["source"] or snapshot.get("pinned")!=wanted["pinned"]):
            fail("candidate")
        if (reply["sensitivity"]!=wanted or reply.get("status")!="verified"
                or reply.get("applied") is not False or reply.get("financial") is not False
                or reply.get("probability","missing") is not None
                or reply.get("target")!=case["target"] or reply.get("fields")!=[a,b]
                or reply.get("subject")!=case["periods"][1] or reply.get("feasible") is not None
                or refs!={r[-1] for r in expected_reads} or "分母" not in text
                or ("核准" if wanted["source"]=="approved" else "假设") not in text):
            fail("sensitivity")
            result["wrong"] += 1
        else:
            for r in wanted["rows"]:
                result["checks"] += 1
                result["lost"] += int(not r["after"])
                result["gained"] += int(not r["before"])
                result["equal"] += int(r["threshold"]==wanted["percent"])
                result["tied"] += int(len(r["bottleneck"])>1)
        if reply.get("steps")!=steps or reply.get("work")!=work:
            fail("plan")
        result["steps"] += len(reply.get("steps",[]))
        result["work"] += reply.get("work",0)
    result["failures"] = sorted(set(result["failures"]))
    return result
