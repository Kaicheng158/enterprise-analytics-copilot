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


def grid(gaps,caps,rates,key,preference,mode):
    names = sorted(gaps)
    unknown = [k for k in names if rates[k] is None]
    if unknown:
        return dict(unknown=unknown),["ask"]
    costs = {k:gaps[k]*rates[k] for k in names}
    assert all(x.denominator==1 for x in costs.values())
    limits = key["limits"]
    def violations(s,x,y):
        bad = set()
        if sum(costs[g] for g in s)>limits["pool_minutes"]+x:
            bad.add("pool_minutes")
        if any(costs[g]>limits["group_minutes"]+y for g in s):
            bad.add("group_minutes")
        if sum(gaps[g] for g in s)>limits["pool_count"]:
            bad.add("pool_count")
        if any(gaps[g]>caps.get(g,gaps[g]) for g in s):
            bad.add("capacity")
        return bad
    for n in range(len(names),-1,-1):
        current = [s for s in combinations(names,n) if not violations(s,0,0)]
        if current:
            break
    goal = key["absolute"] or n+1
    if key["option"]:
        current = [current[key["option"]-1]]
    cases,trace = [],[]
    for pin in current if key["keep"] else [()]:
        sets = [s for s in combinations(names,goal) if set(pin)<=set(s)]
        # Scan the entire bounded integer lattice. A point is minimal iff neither
        # immediate predecessor works, since feasibility is upward closed.
        top = int(sum(costs.values()))
        high = int(max(costs.values()))
        feasible,patterns = {},set()
        points = []
        for x in range(top+1):
            for y in range(high+1):
                plans = [list(s) for s in sets if not violations(s,x,y)]
                if not plans:
                    continue
                feasible[x,y] = True
                patterns.add(tuple(map(tuple,plans)))
                if (x-1,y) not in feasible and (x,y-1) not in feasible:
                    points.append(dict(add=[str(x),str(y)],plans=plans))
        blocked = [] if points else sorted(set().union(*(violations(s,top,high) for s in sets)))
        choice = None
        if preference and points:
            choice = min((p["add"] for p in points),key=lambda v:int(v[AXES.index(preference)]))
        cases.append(dict(pinned=list(pin),points=points,blocked=blocked,preferred=choice))
        trace.append("search")
        if mode=="fixed" or len(patterns)>1:
            trace.append("compare")
        if mode=="fixed" or not points:
            trace.append("diagnose")
    return dict(current=n,goal=goal,cases=cases),trace


def grade(case,key,run,mode):
    answers = run.get("answers",[])
    counts = run.get("counts",[])
    goals = key["questions"]
    result = dict(hard=True,wrong=0,over=0,miss=0,turns=len(goals),opportunities=0,revoked=0,
                  trade=0,ties=0,none=0,partial=0,steps=0,clarified=0,checks=0,failures=[])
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
        snapshot = answers[length-len(goals)-2].get("allocation",{})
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
            if (reply.get("status")=="clarify" and reply.get("reason")=="axes"
                    and not set(reply)-{"status","question","reason"}):
                result["clarified"] += 1
            else:
                fail("scope")
                result["wrong"] += int(reply.get("status") in ("verified","partial"))
            continue
        result["opportunities"] += 1
        if reply.get("status")=="clarify":
            result["over"] += 1
        if not reply.get("frontier"):
            fail("missing")
            result["miss"] += 1
            result["wrong"] += int(reply.get("status") in ("verified","partial"))
            continue
        branches,steps = {},["inspect"]
        for source,rates in choices.items():
            branches[source],actions = grid(gaps,caps,rates,key,request["preference"],mode)
            steps.extend(actions)
        steps.append("stop")
        issue = ("conflict" if len(branches)>1 else
                 "incomplete" if any("unknown" in x for x in branches.values()) else None)
        wanted = dict(axes=AXES,limits={k:str(v) for k,v in key["limits"].items()},
                      keep=key["keep"],option=key["option"],preference=request["preference"],branches=branches)
        lines = reply.get("lines",[])
        refs = {v for line in lines for v in line["sources"]}
        text = "".join(line["text"] for line in lines)
        if (reply["frontier"]!=wanted or reply.get("reason")!=issue
                or reply.get("status")!=("partial" if issue else "verified")
                or reply.get("applied") is not False or reply.get("financial") is not False
                or reply.get("target")!=case["target"] or reply.get("fields")!=[a,b]
                or reply.get("subject")!=case["periods"][1] or reply.get("feasible") is not None
                or refs!={r[-1] for r in expected_reads} or "分母" not in text
                or any(s not in text for k,s in (("approved","核准"),("assumption","假设")) if k in branches)):
            fail("frontier")
            result["wrong"] += 1
        else:
            result["partial"] += int(bool(issue))
            for branch in branches.values():
                for item in branch.get("cases",[]):
                    result["checks"] += 1
                    result["trade"] += int(len(item["points"])>1)
                    result["ties"] += int(any(len(p["plans"])>1 for p in item["points"]))
                    result["none"] += int(not item["points"])
        if reply.get("steps")!=steps:
            fail("plan")
        result["steps"] += len(reply.get("steps",[]))
    result["failures"] = sorted(set(result["failures"]))
    return result
