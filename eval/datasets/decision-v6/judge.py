"""Independent raw-cell oracle. No application or generator imports."""
from fractions import Fraction as F
from hashlib import sha256
import json


def digest(data):
    return sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()


def evidence(case, reverse):
    a,b = case["pair"]
    left,right = case["periods"][::1 if reverse else -1]
    cells = {p:{r["group"]:(r[a],r[b]) for r in case["rows"] if r["period"]==p}
             for p in (left,right)}
    n,m = [sum(d for x,d in cells[p].values()) for p in (left,right)]
    values = {"net":{}, "within":{}, "gap":{}}
    for k,(x,d) in cells[left].items():
        y,e = cells[right][k]
        values["net"][k] = F(100*(x*m-y*n),n*m)
        if d*e:
            values["within"][k] = F(100*(x*e-y*d),d*e)
        if case["target"] and d:
            side,t = case["target"]
            diff = t*d-100*x
            values["gap"][k] = F(max(0,diff if side=="higher" else -diff),100)
    cards = {}
    for kind,series in values.items():
        if len(series)!=len(cells[left]):
            continue
        total = sum(series.values())
        scores = {k:(abs(v) if kind=="within" else v*total if kind=="net" else v)
                  for k,v in series.items()}
        cards[kind] = dict(values={k:str(v) for k,v in series.items()},
                           leaders=sorted(k for k,s in scores.items() if s==max(scores.values()) and s>0),
                           unit="events" if kind=="gap" else "pp")
    return left,right,cards,cells


def check(ok, message):
    if not ok:
        raise ValueError(message)


def grade(case, key, run, arm):
    result = dict(hard=False,covered=False,focused=False,panels=0)
    try:
        a,b = case["pair"]
        l,r,cards,cells = evidence(case,key["family"]=="reverse")
        steps = run["answers"]
        check(len(steps)==len(key["goals"])+1, "length")
        initial = steps[0]
        old,new = [sum(F(x) for x,d in cells[p].values())/sum(d for x,d in cells[p].values())
                   for p in case["periods"]]
        check(initial["status"]=="verified" and initial["periods"]==case["periods"] and
              initial["measure"]["fields"]==[a,b] and
              [F(initial["measure"][k]) for k in ("before","after","delta")]==[old,new,new-old], "initial")
        reads = [[b,False],[a,False]]
        if new<old:
            reads.extend([[a,True],[b,True]])
        focus = True
        covered = True
        for index,step in enumerate(steps):
            if index:
                goal = key["goals"][index-1]
                expected = ("stop" if goal=="stop" else "clarify" if goal not in cards and goal!="open"
                            else "verified")
                check(step["status"]==expected and step["goal"]==goal,"routing")
                check(step["subject"]==l and step["reference"]==r and step["fields"]==[a,b],"binding")
                check(step["causal"] is False and step["financial"] is False,"limits")
                seen = step["cards"]
                if expected!="verified":
                    check(not seen and step["lines"] and not any(x["sources"] for x in step["lines"]), "refusal")
                    reason = "insufficient" if goal=="stop" else "target" if goal=="gap" else "group_base"
                    check(step["reason"]==reason,"reason")
                else:
                    wanted = set(cards) if goal=="open" else {goal}
                    check(bool(seen) and all(k in cards and v==cards[k] for k,v in seen.items()),"facts")
                    result["panels"] += len(seen)
                    focus &= set(seen)==wanted
                    covered &= wanted<=set(seen)
                    check(set(seen)==(set(cards) if arm=="rule" else wanted),"policy")
                    check(step["target"]==(case["target"] if "gap" in seen else None),"scenario")
                    check(step["cells"]=={k:[*v,*cells[r][k]] for k,v in cells[l].items()},"cells")
                    check(len(step["lines"])>=len(seen) and
                          "因果" in "".join(x["text"] for x in step["lines"]), "boundary")
                if len(reads)==2 and (expected=="verified" or step["reason"]=="group_base"):
                    reads.extend([[a,True],[b,True]])
            check(run["counts"][index]==len(reads),"trajectory")
            refs = {digest([case["rows"],name,"split" if split else "series"]) for name,split in reads}
            cited = {ref for line in step["lines"] for ref in line["sources"]}
            check(cited<=refs and (not index or not step["cards"] or cited==refs),"receipt")
        check(run["reads"]==[[name,split,digest([case["rows"],name,"split" if split else "series"])]
                             for name,split in reads],"reads")
        result.update(hard=True,covered=covered,focused=focus)
    except (KeyError,TypeError,IndexError,ValueError,ZeroDivisionError) as error:
        result["failure"] = str(error)[:60]
    return result
