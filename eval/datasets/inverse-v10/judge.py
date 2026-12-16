"""Exhaustive forward feasibility at increasing integer increments. No product imports."""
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
    if key["assumption"] and not key["selected"]:
        choices["assumption"] = dict.fromkeys(groups,F(key["assumption"]))
    return groups,capacity,choices


def forward(gaps,capacity,rates,limits,request):
    names = sorted(k for k,d in gaps.items() if d)
    if any(rates[k] is None for k in names):
        return dict(unknown=[k for k in names if rates[k] is None])
    resource = request["resource"]
    def bad(groups,delta):
        bounds = limits.copy()
        bounds[resource] += delta
        failures = set()
        cost = [rates[g]*gaps[g] for g in groups]
        if sum(cost)>bounds["pool_minutes"]:
            failures.add("pool_minutes")
        if any(x>bounds["group_minutes"] for x in cost):
            failures.add("group_minutes")
        if sum(gaps[g] for g in groups)>bounds.get("pool_count",10**6):
            failures.add("pool_count")
        if any(gaps[g]>capacity.get(g,10**6) for g in groups):
            failures.add("capacity")
        return failures
    current = []
    for n in range(len(names),-1,-1):
        current = [s for s in combinations(names,n) if not bad(s,0)]
        if current:
            break
    goal = request["absolute"] or n+1
    cases = []
    for prior in (current if request["keep"] else [()]):
        sets = [s for s in combinations(names,goal) if set(prior)<=set(s)]
        # Every tested portfolio has integral total time. The largest possible
        # consumption bounds the scan even if another hard constraint binds.
        upper = sum(gaps[g]*(rates[g] if "minutes" in resource else 1) for g in names)
        assert int(upper)==upper
        record = dict(pinned=list(prior),delta=None,solutions=[],blockers=[])
        for delta in range(int(upper)+1):
            feasible = [list(s) for s in sets if not bad(s,delta)]
            if feasible:
                record.update(delta=str(delta),solutions=feasible)
                break
        else:
            record["blockers"] = sorted(set().union(*(bad(s,upper) for s in sets))) if sets else ["groups"]
        cases.append(record)
    return dict(current=n,goal=goal,cases=cases)


def grade(case,key,run):
    answers = run.get("answers",[])
    counts = run.get("counts",[])
    goals = key["questions"]
    result = dict(hard=True,wrong=0,over=0,miss=0,turns=len(goals),opportunities=0,revoked=0,
                  multiple=0,none=0,partial=0,checks=0,failures=[])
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
        snapshot = answers[length-len(goals)-1].get("allocation",{})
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
        result["opportunities"] += 1
        branches = {k:forward(gaps,caps,v,key["limits"],request) for k,v in choices.items()}
        issue = ("conflict" if len(branches)>1 else
                 "incomplete" if any("unknown" in x for x in branches.values()) else None)
        if reply.get("status")=="clarify":
            result["over"] += 1
        if not reply.get("inverse"):
            fail("missing")
            result["miss"] += 1
            if reply.get("status")=="verified":
                result["wrong"] += 1
            continue
        lines = reply.get("lines",[])
        refs = {v for line in lines for v in line["sources"]}
        text = "".join(line["text"] for line in lines)
        wanted = dict(resource=request["resource"],keep=request["keep"],branches=branches,
                      limits={k:str(v) for k,v in key["limits"].items()})
        if (reply["inverse"]!=wanted or reply.get("reason")!=issue
                or reply.get("status")!=("partial" if issue else "verified")
                or reply.get("financial") is not False or reply.get("feasible") is not None
                or reply.get("subject")!=case["periods"][1] or reply.get("fields")!=[a,b]
                or reply.get("target")!=case["target"] or reply.get("applied") is not False
                or "分母" not in text or refs!={r[-1] for r in expected_reads}
                or any(s not in text for k,s in (("approved","核准"),("assumption","假设")) if k in branches)):
            fail("inverse")
            result["wrong"] += 1
        else:
            result["partial"] += int(bool(issue))
            for branch in branches.values():
                for item in branch.get("cases",[]):
                    result["checks"] += 1
                    result["multiple"] += int(len(item["solutions"])>1)
                    result["none"] += int(item["delta"] is None)
    result["failures"] = sorted(set(result["failures"]))
    return result
