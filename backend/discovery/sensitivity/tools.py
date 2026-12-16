"""Exact one-axis stresses over the full private candidate certificate."""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations

from ..core import need

AXES = ("pool_minutes","group_minutes")


@dataclass(frozen=True)
class Stress:
    axis: str
    percent: F
    interval: bool = False
    group: str | None = None

    def __post_init__(self):
        need(self.axis in ("demand",*AXES),"sensitivity_axis","clarify")
        need(type(self.percent) is F and self.percent>=-100,"sensitivity_amount","clarify")
        need(not self.interval or 0<=self.percent*(1 if self.axis=="demand" else -1)<=100,
             "sensitivity_direction","clarify")
        need(not self.group or self.axis=="demand","sensitivity_axis","clarify")

    @property
    def tightening(self):
        return self.percent>=0 if self.axis=="demand" else self.percent<=0


def propose(tightening,*,fixed):
    return "reuse" if tightening and not fixed else "enumerate"


def boundary(stress,groups,minutes,base):
    """Only constraints with a nonzero slope can change status."""
    if stress.axis!="demand":
        index = AXES.index(stress.axis)
        used = (sum(minutes),max(minutes))[index]
        if not base[index]:
            return None,[]
        return 100*(used/base[index]-1),[stress.axis]
    moving = [v for g,v in zip(groups,minutes,strict=True) if not stress.group or stress.group==g]
    if not moving:
        return None,[]
    constant = sum(minutes)-sum(moving)
    edges = ((base[0]-constant)/sum(moving),base[1]/max(moving))
    first = min(edges)
    return 100*(first-1),[k for k,v in zip(AXES,edges) if v==first]


def inspect(stress,data,proof,*,fixed=False):
    need(type(stress) is Stress,"unauthorized_plan")
    source = proof["source"]
    gaps,cap = data["need"],data["capacity"]
    need(data["selected"]==source or not data["selected"] and len(data["variants"])==1,
         "sensitivity_source","clarify")
    variant = data["variants"][source]
    need(not variant["unknown"],"sensitivity_evidence","clarify")
    names = sorted(g for g,n in gaps.items() if n)
    need(stress.group is None or stress.group in names,"sensitivity_group","clarify")
    limits = {k:F(v) for k,v in data["limits"].items()}
    limits.update(zip(proof["axes"],map(F,proof["candidate"]),strict=True))
    need(all(k in limits for k in AXES),"sensitivity_context","clarify")
    base = tuple(limits[k] for k in AXES)
    factor = 1+stress.percent/100
    tested = tuple(v*factor if k==stress.axis else v for k,v in zip(AXES,base))
    action = propose(stress.tightening,fixed=fixed)
    need(action=="enumerate" or action=="reuse" and stress.tightening,"unauthorized_plan")
    pin = proof["pinned"]
    if action=="reuse":
        options = proof["plans"]
    elif "restricted" in proof:
        options = [sorted(proof["restricted"])]
    else:
        options = (s for s in combinations(names,max(proof["goal"],len(pin))) if set(pin)<=set(s))
    rows,work = [],0
    for groups in options:
        work += 1
        counts = [gaps[g] for g in groups]
        if (sum(counts)>limits.get("pool_count",sum(counts)) or
                max(counts)>limits.get("group_count",max(counts)) or
                any(gaps[g]>cap.get(g,gaps[g]) for g in groups)):
            continue
        minutes = [F(variant["minutes"][g])*gaps[g] for g in groups]
        before = sum(minutes)<=base[0] and max(minutes)<=base[1]
        changed = [v*factor if stress.axis=="demand" and stress.group in (None,g) else v
                   for g,v in zip(groups,minutes,strict=True)]
        usage = (sum(changed),max(changed))
        violated = [k for k,u,v in zip(AXES,usage,tested) if u>v]
        if not before and violated:
            continue
        threshold,binding = boundary(stress,groups,minutes,base)
        rows.append(dict(groups=list(groups),before=before,after=not violated,violations=violated,
                         usage=list(map(str,usage)),threshold=None if threshold is None else str(threshold),
                         bottleneck=binding))
    need([r["groups"] for r in rows if r["before"]]==proof["plans"],"candidate_mismatch")
    result = dict(source=source,axis=stress.axis,percent=str(stress.percent),interval=stress.interval,
                  candidate=list(map(str,base)),tested=list(map(str,tested)),
                  goal=proof["goal"],pinned=list(pin),rows=rows)
    if stress.group:
        result["group"] = stress.group
    return result,["bind",action,"stress","stop"],work
