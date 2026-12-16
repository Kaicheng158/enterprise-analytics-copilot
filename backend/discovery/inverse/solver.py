"""Read-only inverse search over a verified forward allocation."""
from dataclasses import dataclass,replace
from fractions import Fraction as F
from itertools import combinations
from math import ceil

from ..core import need


@dataclass(frozen=True)
class Goal:
    resource: str = "pool_minutes"
    extra: int = 1
    absolute: int | None = None
    keep: bool = False
    option: int | None = None
    whole: bool = False
    compare: bool = False

    def __post_init__(self):
        need(self.resource in ("pool_minutes","group_minutes","pool_count","group_count"),
             "dimension","clarify")
        for n in (self.extra,self.absolute,self.option):
            need(n is None or type(n) is int and 1<=n<=999,"goal_size","clarify")
        need(self.extra is not None and (not self.option or self.keep),"option","clarify")


def demand(groups,gaps,rates):
    durations = [gaps[g]*F(rates[g]) for g in groups]
    events = [gaps[g] for g in groups]
    return dict(pool_minutes=sum(durations),group_minutes=max(durations,default=0),
                pool_count=sum(events),group_count=max(events,default=0))


def minimum(goal,allocation,branch,pinned,size):
    gaps,capacity = allocation["need"],allocation["capacity"]
    rates = branch["minutes"]
    limits = {k:F(v) for k,v in allocation["limits"].items()}
    names = sorted(k for k,n in gaps.items() if n and k not in pinned)
    dimension = goal.resource
    need(dimension in limits,"dimension","clarify")
    size = max(size,len(pinned))
    candidates,violations = [],[]
    for chosen in combinations(names,size-len(pinned)):
        groups = sorted((*pinned,*chosen))
        used = demand(groups,gaps,rates)
        blocked = sorted(k for k,v in limits.items() if k!=dimension and used[k]>v)
        if any(gaps[k]>capacity.get(k,gaps[k]) for k in groups):
            blocked.append("capacity")
        if blocked:
            violations.append((groups,blocked,used))
            continue
        # Fixed membership gives a sharp lower bound on the one variable.
        delta = max(F(0),used[dimension]-limits[dimension])
        candidates.append((ceil(delta) if goal.whole else delta,groups,used))
    candidates.sort(key=lambda x:(x[0],x[2][dimension],x[1]))
    best = candidates[0][0] if candidates else None
    blockers = []
    if best is None:
        blockers = sorted({k for _,reasons,_ in violations for k in reasons}) or ["groups"]
    row = dict(pinned=list(pinned),delta=str(best) if best is not None else None,
               solutions=sorted(groups for cost,groups,_ in candidates if cost==best),blockers=blockers)
    return row,candidates,violations


def solve(goal,allocation):
    """Never infer a real commitment from the order of a tied result."""
    selected = allocation["selected"]
    branches,details = {},{}
    need(allocation["variants"],"missing_effort","clarify")
    for origin,branch in allocation["variants"].items():
        if selected and selected!=origin:
            continue
        if branch["unknown"]:
            branches[origin] = dict(unknown=sorted(branch["unknown"]))
            continue
        current = [entry["groups"] for entry in branch["plans"]] or [[]]
        count = len(current[0])
        size = goal.absolute if goal.absolute is not None else count+goal.extra
        if goal.option:
            need(bool(branch["plans"]) and goal.option<=len(current),"option","clarify")
            current = [current[goal.option-1]]
        if not goal.keep:
            current = [[]]
        work = [minimum(goal,allocation,branch,pin,size) for pin in current]
        branches[origin] = dict(current=count,goal=size,cases=[row for row,_,_ in work])
        details[origin] = work
    return dict(resource=goal.resource,keep=goal.keep,limits=dict(allocation["limits"]),
                branches=branches),details


def compare(goal,allocation):
    return solve(replace(goal,keep=not goal.keep,option=None,compare=False),allocation)
