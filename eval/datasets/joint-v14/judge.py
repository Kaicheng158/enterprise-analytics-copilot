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


def verify(case,key,request,mode,previous):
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
    delta = request["delta"]
    names_for_axis = ["demand",*AXES]
    groups = [s for s in combinations(names,size+1) if set(pin)<=set(s)]
    original = key["totals"]
    def evaluate(s,mask):
        f = [F(100+(x if mask&(1<<i) else 0),100) for i,x in enumerate(delta)]
        times = [cost[g]*f[0] for g in s]
        p,l = original[0]*f[1],original[1]*f[2]
        failed = []
        if sum(times)>p:
            failed.append("pool_minutes")
        if any(t>l for t in times):
            failed.append("group_minutes")
        return failed,times,p,l
    rows,leaders = [],[]
    for s in groups:
        if hard(s):
            continue
        start = not evaluate(s,0)[0]
        bad,times,p,l = evaluate(s,7)
        if not start and bad:
            continue
        passes = [not evaluate(s,m)[0] for m in range(8)]
        flips = [mask for mask in range(8) if passes[mask]!=start]
        reasons = []
        if start!=passes[-1]:
            for mask in flips:
                if not any(m!=mask and m&mask==m for m in flips):
                    reasons.append([name for i,name in enumerate(names_for_axis) if mask&(1<<i)])
        # Substitute each equality into the complete scenario, checking every member.
        edges = {p/sum(times)}|{l/t for t in times}
        edge, = [e for e in edges if sum(e*t for t in times)<=p and all(e*t<=l for t in times)]
        binding = (["pool_minutes"] if sum(times)*edge==p else [])+(["group_minutes"] if any(t*edge==l for t in times) else [])
        rows.append(dict(groups=list(s),before=start,after=not bad,violations=bad,
                         usage=list(map(str,(sum(times),max(times)))),headroom=str(100*(edge-1)),
                         binding=binding,flips=sorted(reasons)))
    ok = [r for r in rows if r["after"]]
    leaders = [r["groups"] for r in ok if all(F(r["headroom"])>=F(x["headroom"]) for x in ok)]
    old = [r["groups"] for r in rows if r["before"]]
    tested = [str(F(v*(100+k),100)) for v,k in zip(original,delta[1:])]
    wanted = dict(source=source,delta=list(map(str,delta)),candidate=list(map(str,original)),
                  tested=tested,goal=size+1,pinned=list(pin),rows=rows,leaders=leaders)
    if mode=="candidate" and delta==previous:
        return wanted,old,["guard","redisplay"],0
    reuse = mode=="candidate" and max(delta[1:])<=delta[0]
    return wanted,old,["guard","reuse" if reuse else "enumerate","attribute","render"],len(old) if reuse else len(groups)


def grade(case,key,run,mode):
    answers = run.get("answers",[])
    counts = run.get("counts",[])
    goals = key["questions"]
    result = dict(hard=True,wrong=0,over=0,miss=0,turns=len(goals),opportunities=0,revoked=0,
                  lost=0,gained=0,combined=0,tied=0,brief=0,detail=0,restored=0,work=0,steps=0,clarified=0,checks=0,failures=[])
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
    previous = None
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
        if request["view"]=="restore":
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
        if not reply.get("joint"):
            fail("missing")
            result["miss"] += 1
            result["wrong"] += int(reply.get("status") in ("verified","partial"))
            continue
        wanted,old,steps,work = verify(case,key,request,mode,previous)
        previous = request["delta"]
        lines = reply.get("lines",[])
        refs = {v for line in lines for v in line["sources"]}
        text = "".join(line["text"] for line in lines)
        snapshot = prior.get("proposal",{})
        if (snapshot.get("plans")!=old or snapshot.get("candidate")!=wanted["candidate"]
                or snapshot.get("source")!=wanted["source"] or snapshot.get("pinned")!=wanted["pinned"]):
            fail("candidate")
        if (reply["joint"]!=wanted or reply.get("view")!=request["view"] or reply.get("status")!="verified"
                or reply.get("applied") is not False or reply.get("financial") is not False
                or reply.get("probability","missing") is not None
                or reply.get("target")!=case["target"] or reply.get("fields")!=[a,b]
                or reply.get("subject")!=case["periods"][1] or reply.get("feasible") is not None
                or refs!={r[-1] for r in expected_reads} or "分母" not in text
                or ("核准" if wanted["source"]=="approved" else "假设") not in text):
            fail("joint")
            result["wrong"] += 1
        else:
            result["brief"] += int(request["view"]=="brief")
            result["detail"] += int(request["view"]=="detail")
            result["tied"] += int(len(wanted["leaders"])>1)
            for r in wanted["rows"]:
                result["checks"] += 1
                result["lost"] += int(not r["after"])
                result["gained"] += int(not r["before"])
                result["combined"] += int(any(len(c)>1 for c in r["flips"]))
        if (("最稳" not in text or "用时" not in text or "÷" not in text) and wanted["leaders"]
                or not wanted["leaders"] and "无解" not in text
                or any(" + ".join(g) not in text for g in wanted["leaders"])
                or request["view"]=="brief" and len(text)>220
                or request["view"]=="detail" and any(" + ".join(r["groups"]) not in text for r in wanted["rows"])):
            fail("display")
        if reply.get("steps")!=steps or reply.get("work")!=work:
            fail("plan")
        result["steps"] += len(reply.get("steps",[]))
        result["work"] += reply.get("work",0)
    result["failures"] = sorted(set(result["failures"]))
    return result
