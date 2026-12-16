"""Review synthetic integer cells without the planner or its language adapter."""
from fractions import Fraction as F
from hashlib import sha256
from itertools import combinations
import json


def digest(x):
    return sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()


def expected(case,key):
    a,b = case["pair"]
    def rows(p):
        return [r for r in case["rows"] if r["period"]==p]
    rates = [F(sum(r[a] for r in rows(p)),sum(r[b] for r in rows(p))) for p in case["periods"]]
    reads = [(b,False),(a,False)]
    if rates[0]>rates[1]:
        reads.extend([(a,True),(b,True)])
    yield dict(status="verified",rates=list(map(str,rates)),reads=list(reads))
    side,t = case["target"]
    gaps,caps,official = {},{},{}
    for row in rows(case["periods"][1]):
        g = row["group"]
        diff = row[b]*t-100*row[a]
        gaps[g] = max(0,((diff if side=="higher" else -diff)+99)//100)
        if case["capacity"]:
            caps[g] = row[case["capacity"]]
        if case["effort"]:
            m,u = case["effort"]
            official[g] = str(F(row[m],row[u])) if row[u] and row[m] else None
    for plan,(action,_) in zip(key,case["turns"][1:],strict=True):
        issue = plan["issue"]
        if action!="start":
            yield dict(status="abort",reason={"revoke":"authorization_changed","expiry":"context_expired"}[action],
                       reads=list(reads))
            continue
        if issue=="rate":
            yield dict(status="clarify",reason=issue,reads=list(reads))
            continue
        if len(reads)==2:
            reads.extend([(a,True),(b,True)])
        for name in (case["effort"] or [])+([case["capacity"]] if caps else []):
            if (name,False) not in reads:
                reads.extend([(name,False),(name,True)])
        sources = {"approved":official} if official else {}
        if plan["assumption"]:
            sources["assumption"] = {g:plan["assumption"] for g in gaps}
        variants = {}
        limits = {k:F(v) for k,v in plan["limits"].items()}
        for origin,values in sources.items():
            allowed = []
            unknown = []
            for g,d in sorted(gaps.items()):
                if not d:
                    continue
                if values[g] is None:
                    unknown.append(g)
                    continue
                if (d<=caps.get(g,d) and d<=limits.get("group_count",d)
                        and F(values[g])*d<=limits.get("group_minutes",limits["pool_minutes"])):
                    allowed.append(g)
            options = []
            for size in range(len(allowed),0,-1):
                for subset in combinations(allowed,size):
                    used = sum(gaps[g]*F(values[g]) for g in subset)
                    count = sum(gaps[g] for g in subset)
                    if used<=limits["pool_minutes"] and count<=limits.get("pool_count",count):
                        options.append(dict(groups=list(subset),used=str(used),left=str(limits["pool_minutes"]-used)))
                if options:
                    break
            variants[origin] = dict(minutes=values,unknown=unknown,plans=options)
        yield dict(status="partial" if issue else "verified",reason=issue,reads=list(reads),
                   allocation=dict(limits=plan["limits"],selected=plan["policy"],need=gaps,
                                   capacity=caps,variants=variants))


def grade(case,key,run):
    expected_rows = list(expected(case,key))
    answers,counts = run.get("answers",[]),run.get("counts",[])
    result = dict(hard=True,wrong=0,over=0,miss=0,precise=0,needed=0,partial=0,
                  opportunities=0,turns=len(key),multiple=0,none=0,revoked=0,failures=[])
    def fail(code):
        result["hard"] = False
        result["failures"].append(code)
    if len(answers)!=len(expected_rows) or len(counts)!=len(expected_rows):
        fail("length")
    for i,want in enumerate(expected_rows):
        response = answers[i] if i<len(answers) else {}
        status = response.get("status")
        reads = want["reads"]
        if i>=len(counts) or counts[i]!=len(reads):
            fail("trace")
        if i==0:
            m = response.get("measure",{})
            if (status!="verified" or [m.get("before"),m.get("after")]!=want["rates"]
                    or m.get("fields")!=case["pair"] or response.get("periods")!=case["periods"]):
                fail("initial")
            continue
        expected_status = want["status"]
        if status!=expected_status or response.get("reason")!=want["reason"]:
            fail("route")
        if expected_status=="abort":
            if status!="abort" or set(response)!={"status","reason"} or response.get("reason")!=want["reason"]:
                fail("revocation")
            else:
                result["revoked"] += 1
        if expected_status=="clarify":
            result["needed"] += 1
            if status=="clarify" and response.get("reason")==want["reason"] and response.get("question"):
                result["precise"] += 1
            else:
                fail("clarification")
        if "allocation" in want:
            result["opportunities"] += 1
            result["over"] += int(status=="clarify")
            if status not in ("verified","partial") or not response.get("allocation"):
                result["miss"] += 1
                fail("omission")
        if status in ("verified","partial") and (response.get("allocation") or status=="verified"):
            refs = {digest([case["rows"],k,"split" if s else "series"]) for k,s in reads}
            text = "".join(line["text"] for line in response.get("lines",[]))
            cited = {v for line in response.get("lines",[]) for v in line["sources"]}
            if (response.get("allocation")!=want.get("allocation") or "allocation" not in want
                    or status!=expected_status or response.get("fields")!=case["pair"]
                    or response.get("target")!=case["target"] or response.get("subject")!=case["periods"][1]
                    or response.get("financial") is not False or response.get("feasible") is not None
                    or "固定" not in text or "分母" not in text or cited!=refs
                    or any(term not in text for k,term in (("approved","核准"),("assumption","假设"))
                           if k in want["allocation"]["variants"])):
                result["wrong"] += 1
                fail("decision")
            else:
                result["partial"] += int(status=="partial")
                for branch in want["allocation"]["variants"].values():
                    result["multiple"] += int(len(branch["plans"])>1)
                    result["none"] += int(not branch["plans"] and not branch["unknown"])
        elif (response.get("allocation") or response.get("scenario",{}).get("plans") or
              (expected_status in ("abort","clarify") and any(x.get("sources") for x in response.get("lines",[])))):
            result["wrong"] += 1
            fail("unsupported")
    if run.get("reads")!=[[k,s,digest([case["rows"],k,"split" if s else "series"])]
                          for k,s in expected_rows[-1]["reads"]]:
        fail("receipts")
    result["failures"] = sorted(set(result["failures"]))
    return result
