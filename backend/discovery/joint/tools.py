"""Joint changes from a single certified baseline, with counterfactual witnesses."""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations

from ..core import need
from ..sensitivity.tools import AXES

FIELDS = ("demand",*AXES)


@dataclass(frozen=True)
class Scenario:
    demand: F = F(0)
    pool_minutes: F = F(0)
    group_minutes: F = F(0)

    def __post_init__(self):
        need(all(type(x) is F and x>=-100 for x in self.vector),"joint_amount","clarify")

    @property
    def vector(self):
        return self.demand,self.pool_minutes,self.group_minutes

    @property
    def contained(self):
        # Both normalized budgets must be no larger than the original.
        return self.demand>-100 and max(self.pool_minutes,self.group_minutes)<=self.demand


def propose(cached,contained,full):
    if full:
        return "enumerate"
    if cached:
        return "redisplay"
    return "reuse" if contained else "enumerate"


def changes_that_flip(original,delta,passes):
    """Look for inclusion-minimal sufficient changes, not causal effects."""
    varying = [i for i,x in enumerate(delta) if x]
    minimal = []
    for size in range(1,len(varying)+1):
        for selected in combinations(varying,size):
            if any(set(prior)<=set(selected) for prior in minimal):
                continue
            if passes(selected)!=original:
                minimal.append(selected)
    return sorted([FIELDS[i] for i in item] for item in minimal)


def evaluate(groups,times,base,scenario):
    use = sum(times),max(times)
    delta = scenario.vector
    factors = tuple(1+x/100 for x in delta)
    final = tuple(x*factors[0] for x in use)
    budgets = tuple(x*f for x,f in zip(base,factors[1:],strict=True))
    before = all(x<=y for x,y in zip(use,base))
    bad = [k for k,x,y in zip(AXES,final,budgets) if x>y]
    if not before and bad:
        return None
    def passes(selected):
        scale = factors[0] if 0 in selected else 1
        return all(x*scale<=y*(factors[i] if i in selected else 1)
                   for i,(x,y) in enumerate(zip(use,base),1))
    flips = changes_that_flip(before,delta,passes) if before==bool(bad) else []
    # A zero duration has no finite multiplicative failure threshold.
    slack = [(k,100*(y/x-1)) for k,x,y in zip(AXES,final,budgets) if x]
    limit = min((s for _,s in slack),default=None)
    return dict(groups=list(groups),before=before,after=not bad,violations=bad,
                usage=list(map(str,final)),headroom=str(limit) if limit is not None else None,
                binding=[k for k,s in slack if s==limit],flips=flips)


def investigate(data,proof,scenario,*,full=False,cached=None):
    need(type(scenario) is Scenario,"unauthorized_plan")
    source = proof["source"]
    need(data["selected"]==source or not data["selected"] and len(data["variants"])==1,
         "sensitivity_source","clarify")
    variant = data["variants"][source]
    need(not variant["unknown"],"sensitivity_evidence","clarify")
    limits = {k:F(v) for k,v in data["limits"].items()}
    limits.update(zip(proof["axes"],map(F,proof["candidate"]),strict=True))
    need(all(k in limits for k in AXES),"sensitivity_context","clarify")
    base = tuple(limits[k] for k in AXES)
    valid = cached is not None and cached[0] is proof and cached[1]==scenario
    action = propose(valid,scenario.contained,full)
    if action=="redisplay":
        need(valid,"unauthorized_plan")
        return cached[2],["guard",action],0
    need(action=="enumerate" or action=="reuse" and scenario.contained,"unauthorized_plan")
    gaps,cap,pin = data["need"],data["capacity"],proof["pinned"]
    names = sorted(k for k,n in gaps.items() if n)
    if action=="reuse":
        sets = proof["plans"]
    elif "restricted" in proof:
        sets = [sorted(proof["restricted"])]
    else:
        sets = (s for s in combinations(names,max(proof["goal"],len(pin))) if set(pin)<=set(s))
    work,rows = 0,[]
    for groups in sets:
        work += 1
        counts = [gaps[g] for g in groups]
        if ("pool_count" in limits and sum(counts)>limits["pool_count"] or
                "group_count" in limits and max(counts)>limits["group_count"] or
                any(gaps[g]>cap.get(g,gaps[g]) for g in groups)):
            continue
        times = [gaps[g]*F(variant["minutes"][g]) for g in groups]
        row = evaluate(groups,times,base,scenario)
        if row:
            rows.append(row)
    need([r["groups"] for r in rows if r["before"]]==proof["plans"],"candidate_mismatch")
    ok = [r for r in rows if r["after"]]
    best = max((F(r["headroom"]) for r in ok if r["headroom"] is not None),default=None)
    leaders = [r["groups"] for r in ok if best is None or r["headroom"]==str(best)]
    tested = [str(v*(1+x/100)) for v,x in zip(base,scenario.vector[1:])]
    result = dict(source=source,delta=list(map(str,scenario.vector)),candidate=list(map(str,base)),
                  tested=tested,goal=proof["goal"],pinned=list(pin),rows=rows,leaders=leaders)
    return result,["guard",action,"attribute","render"],work
