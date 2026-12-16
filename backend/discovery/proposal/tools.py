"""Forward checks and minimal repairs for a private, version-scoped scenario."""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations
from math import ceil

from ..core import need
from ..frontier.tools import compare


@dataclass(frozen=True)
class Candidate:
    totals: tuple[F,F]
    groups: tuple[str,...] = ()

    def __post_init__(self):
        need(type(self.totals) is tuple and len(self.totals)==2 and
             all(type(v) is F and v>=0 for v in self.totals),"candidate_scope","clarify")
        need(type(self.groups) is tuple and all(type(g) is str for g in self.groups)
             and len(self.groups)==len(set(self.groups)),"candidate_groups","clarify")


@dataclass(frozen=True)
class Evidence:
    satisfied: bool
    eligible: int


def propose(evidence,*,fixed):
    """The planner cannot change limits, sources, locks or witnesses."""
    return "repair" if fixed or (not evidence.satisfied and evidence.eligible) else "stop"


def forward(data,source,axes,goal,pin,candidate):
    # Rebuild all target sets from group facts. Prior optimal sets are not a
    # complete feasibility index when a candidate increases both limits.
    gaps = data["need"]
    rates = data["variants"][source]["minutes"]
    names = sorted(g for g,n in gaps.items() if n)
    size = max(goal,len(pin))
    limits = {k:F(v) for k,v in data["limits"].items()}
    limits.update(zip(axes,candidate.totals,strict=True))
    if candidate.groups:
        need(len(candidate.groups)==size and set(pin)<=set(candidate.groups)<=set(names),
             "candidate_groups","clarify")
        options = [tuple(sorted(candidate.groups))]
    else:
        options = combinations(names,size)
    accepted,eligible,reasons = [],{},set()
    for groups in options:
        if not set(pin)<=set(groups):
            continue
        events = [gaps[g] for g in groups]
        minutes = [gaps[g]*F(rates[g]) for g in groups]
        use = dict(pool_count=sum(events),group_count=max(events),
                   pool_minutes=sum(minutes),group_minutes=max(minutes))
        violations = {k for k,v in limits.items() if use[k]>v}
        if any(gaps[g]>data["capacity"].get(g,gaps[g]) for g in groups):
            violations.add("capacity")
        if not violations:
            accepted.append(list(groups))
        hard = violations.difference(axes)
        if hard:
            reasons.update(hard)
        else:
            eligible[groups] = tuple(use[k] for k in axes)
    return accepted,eligible,sorted(reasons) or ["groups"]


def repair(eligible,candidate,whole):
    vectors = defaultdict(list)
    for groups,cost in eligible.items():
        remaining = tuple(max(F(0),v-b) for v,b in zip(cost,candidate.totals,strict=True))
        if whole:
            remaining = tuple(map(ceil,remaining))
        vectors[remaining].append(list(groups))
    return [dict(add=list(map(str,key)),plans=sorted(plans))
            for key,plans in sorted(compare(vectors).items())]


def verify(data,request,source,goal,pin,candidate,*,fixed=False):
    need(type(candidate) is Candidate,"candidate_scope","clarify")
    axes = request.axes
    need(source in data["variants"] and (data["selected"]==source or
         (not data["selected"] and len(data["variants"])==1)),"candidate_source","clarify")
    need(not data["variants"][source]["unknown"],"candidate_evidence","clarify")
    if request.unit=="count":
        need(all(n.denominator==1 for n in candidate.totals),"candidate_scope","clarify")
    accepted,eligible,blocked = forward(data,source,axes,goal,pin,candidate)
    action = propose(Evidence(bool(accepted),len(eligible)),fixed=fixed)
    need(action=="repair" or action=="stop" and (accepted or not eligible),"unauthorized_plan")
    steps,work,repairs = ["bind","verify"],0,[]
    if action=="repair":
        steps.append(action)
        work = len(eligible)
        options = repair(eligible,candidate,request.unit=="minutes" and request.goal.whole)
        if not accepted:
            repairs = options
    steps.append("stop")
    result = dict(source=source,axes=list(axes),goal=goal,pinned=list(pin),
                  candidate=list(map(str,candidate.totals)),limits=dict(data["limits"]),
                  plans=accepted,blocked=[] if eligible else blocked,repairs=repairs)
    if candidate.groups:
        result["restricted"] = list(candidate.groups)
    return result,steps,work
