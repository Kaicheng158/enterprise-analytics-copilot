"""Exact, read-only tools over a verified conversion allocation."""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations
from math import ceil

from ..core import need
from ..inverse.solver import Goal,demand


@dataclass(frozen=True)
class Request:
    goal: Goal
    unit: str
    preference: str | None = None

    @property
    def axes(self):
        return ("pool_"+self.unit,"group_"+self.unit)

    def __post_init__(self):
        need(type(self.goal) is Goal and self.unit in ("minutes","count"),"axes","clarify")
        need(self.preference is None or self.preference in self.axes,"preference","clarify")


@dataclass(frozen=True)
class Evidence:
    unknown: bool
    vectors: int | None = None


def propose(evidence,*,fixed=False):
    """The simulated planner sees availability and search cardinality only."""
    if evidence.unknown:
        return ("ask",)
    if evidence.vectors is None:
        return ("search",)
    steps = []
    if fixed or evidence.vectors>1:
        steps.append("compare")
    if fixed or evidence.vectors==0:
        steps.append("diagnose")
    return tuple(steps)


def search(request,data,variant,pin,size):
    """Return every feasible combination at its componentwise lower bound."""
    limits = {k:F(v) for k,v in data["limits"].items()}
    gaps,capacity = data["need"],data["capacity"]
    names = sorted(k for k,v in gaps.items() if v and k not in pin)
    vectors,excluded = defaultdict(list),[]
    for extra in combinations(names,max(0,size-len(pin))):
        groups = sorted((*pin,*extra))
        used = demand(groups,gaps,variant["minutes"])
        violations = [k for k,v in limits.items() if k not in request.axes and used[k]>v]
        if any(gaps[g]>capacity.get(g,gaps[g]) for g in groups):
            violations.append("capacity")
        if violations:
            excluded.append((groups,violations))
            continue
        delta = tuple(max(F(0),used[k]-limits[k]) for k in request.axes)
        if request.unit=="minutes" and request.goal.whole:
            delta = tuple(map(ceil,delta))
        vectors[delta].append(groups)
    return vectors,excluded


def compare(vectors):
    """Keep all non-dominated points, including all witnesses at equal cost."""
    return {p:plans for p,plans in vectors.items()
            if not any(q!=p and all(a<=b for a,b in zip(q,p,strict=True)) for q in vectors)}


def diagnose(excluded):
    return sorted({code for _,reasons in excluded for code in reasons}) or ["groups"]


def investigate(request,data,*,fixed=False):
    """Validate tool selection independently of the planner. No writes or relaxation."""
    need(type(request) is Request and all(k in data["limits"] for k in request.axes),"axes","clarify")
    goal = request.goal
    steps,branches = ["inspect"],{}
    for origin,variant in data["variants"].items():
        if data["selected"] and origin!=data["selected"]:
            continue
        missing = bool(variant["unknown"])
        first = propose(Evidence(missing),fixed=fixed)
        if missing:
            need(first==("ask",),"unauthorized_plan")
            branches[origin] = dict(unknown=sorted(variant["unknown"]))
            steps.append("ask")
            continue
        need(first==("search",),"unauthorized_plan")
        prior = [p["groups"] for p in variant["plans"]] or [[]]
        count = len(prior[0])
        size = goal.absolute if goal.absolute is not None else count+goal.extra
        if goal.option:
            need(variant["plans"] and goal.option<=len(prior),"option","clarify")
            prior = [prior[goal.option-1]]
        cases = []
        for pin in prior if goal.keep else [[]]:
            vectors,excluded = search(request,data,variant,pin,size)
            steps.append("search")
            plan = propose(Evidence(False,len(vectors)),fixed=fixed)
            need(plan in ((),("compare",),("diagnose",),("compare","diagnose"))
                 and (len(vectors)<=1 or "compare" in plan)
                 and (vectors or "diagnose" in plan),"unauthorized_plan")
            blocked = []
            for tool in plan:
                if tool=="compare":
                    vectors = compare(vectors)
                else:
                    findings = diagnose(excluded)
                    if not vectors:
                        blocked = findings
                steps.append(tool)
            preferred = None
            if request.preference and vectors:
                index = request.axes.index(request.preference)
                preferred = list(map(str,min(vectors,key=lambda p:p[index])))
            points = [dict(add=list(map(str,p)),plans=sorted(plans)) for p,plans in sorted(vectors.items())]
            cases.append(dict(pinned=list(pin),points=points,blocked=blocked,preferred=preferred))
        branches[origin] = dict(current=count,goal=size,cases=cases)
    need(branches,"missing_plan","clarify")
    steps.append("stop")
    return dict(axes=list(request.axes),keep=goal.keep,option=goal.option,
                limits=dict(data["limits"]),preference=request.preference,branches=branches),steps
