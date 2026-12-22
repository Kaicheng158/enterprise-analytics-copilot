"""Offline EV-01. Compare tools with the same user-confirmed goal and authorization."""
from fractions import Fraction as Q
from hashlib import sha256
import json
from copy import deepcopy

from .core import Stop, need


def digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def pools(case, split):
    periods,groups = case["periods"],case["groups"]
    need(len(periods)==2 and periods[0]<periods[1],"period","clarify")
    need(2<=len(groups)<=6 and len(set(groups))==len(groups),"groups")
    totals = {}
    for t,g,a,b in case["rows"]:
        need(t in periods and g in groups and type(a) is type(b) is int and 0<=a<=b,"data")
        pair = totals.setdefault((g if split else "",t),[0,0])
        pair[0]+=a
        pair[1]+=b
    keys = groups if split else [""]
    need(all((g,t) in totals for g in keys for t in periods),"missing","partial")
    return {g:tuple(tuple(totals[g,t]) for t in periods) for g in keys}


def amounts(series,count):
    if count:
        return tuple(Q(a) for a,_ in series)
    need(all(b>0 for _,b in series),"zero_base","partial")
    return tuple(Q(a,b) for a,b in series)


def decompose(split,total):
    a,b = (n for _,n in total)
    within = shift = Q(0)
    for series in split.values():
        x,y = amounts(series,False)
        p,q = Q(series[0][1],a),Q(series[1][1],b)
        within += (y-x)*(p+q)/2
        shift += (q-p)*(x+y)/2
    x,y = amounts(total,False)
    need(within+shift==y-x,"closure")
    return dict(kind="composition",within=str(within),shift=str(shift))


class Session:
    """Only the trusted executor holds the rows. Proposals see prior observations."""
    def __init__(self,case):
        self.case = deepcopy(case)
        self.scope = digest(case)
        self.reads,self.receipts,self.proofs = [],[],[]
        self.changed = False

    def guard(self):
        need(not self.changed and digest(self.case)==self.scope,"scope_changed","denied")

    def read(self,tool):
        self.guard()
        need(tool in ("total","groups","mix") and tool not in self.reads,"tool")
        need(tool==("total","groups","mix")[len(self.reads)],"dependency")
        if tool!="total":
            need(self.case["follow"]=="investigate","outside_goal")
        if tool=="mix":
            need(self.case["goal"]!="count","denominator")
        self.reads.append(tool)
        ref = digest([self.case,self.reads])
        self.receipts.append(ref)
        self.changed = self.case["change"]!="none"
        self.guard()
        if tool=="total":
            self.total = pools(self.case,False)[""]
            value = self.total
        elif tool=="groups":
            self.split = pools(self.case,True)
            for i in (0,1):
                need(tuple(map(sum,zip(*(v[i] for v in self.split.values()))))==self.total[i],"closure")
            value = self.split
        else:
            value = decompose(self.split,self.total)
        self.proofs.append(digest([ref,value]))
        self.guard()
        return deepcopy(value)

    def check(self):
        self.guard()
        for i,proof in enumerate(self.proofs):
            ref = digest([self.case,self.reads[:i+1]])
            values = (self.total if i==0 else self.split if i==1 else decompose(self.split,self.total))
            need(self.receipts[i]==ref and proof==digest([ref,values]),"receipt")


def next_action(arm,goal,follow,observations):
    """Fixed takes all applicable probes, once preselects by request, dynamic reads results."""
    if not observations:
        return "total"
    if follow=="summary":
        return "finish"
    if len(observations)==1:
        return "groups"
    if len(observations)==3 or goal=="count":
        return "finish"
    if arm=="fixed" or (arm=="once" and goal=="open"):
        return "mix"
    if arm=="dynamic":
        net,shifts = observations
        if not shifts or min(shifts.values())<0<max(shifts.values()):
            return "finish"
        if any(net*v<0 for v in shifts.values()) or (net and all(v==0 for v in shifts.values())):
            return "mix"
    return "finish"


def run(case,arm="dynamic",*,propose=next_action):
    session = Session(case)
    measure = finding = None
    observations = []
    status = "verified"
    goal,follow = case["goal"],case["follow"]
    count = goal=="count"
    try:
        need(arm in ("fixed","once","dynamic"),"arm")
        need(goal!="unauthorized","access","denied")
        need(goal in ("count","rate","open"),"confirm","clarify")
        need(follow in ("summary","investigate"),"follow","clarify")
        need(case["change"] in ("none","revoke","revise"),"binding")
        for _ in range(4):
            tool = propose(arm,goal,follow,deepcopy(observations))
            if tool=="finish":
                need(measure and (follow=="summary" or "groups" in session.reads),"omission")
                if follow=="investigate" and not finding:
                    need(arm=="once" and goal=="rate","omission")
                    raise Stop("partial","unexplained")
                break
            value = session.read(tool)
            if tool=="total":
                x,y = amounts(value,count)
                measure = dict(before=str(x),after=str(y),delta=str(y-x),unit="count" if count else "share")
                observations.append(y-x)
            elif tool=="groups":
                shifts = {}
                for g,series in value.items():
                    x,y = amounts(series,count)
                    shifts[g] = y-x
                key = min(shifts,key=lambda k:(shifts[k],k))
                if shifts[key]<0:
                    finding = dict(kind="segment",group=key,delta=str(shifts[key]))
                elif observations[0]>=0:
                    finding = dict(kind="stable")
                elif count:
                    raise Stop("abort","closure")
                else:
                    # No falling group can explain an aggregate decline.
                    finding = None
                observations.append(shifts)

            else:
                need(value["kind"]=="composition","mix")
                if finding is None or observations[0]<0 and min(observations[1].values())>=0:
                    finding = value
                elif observations[0]>0 and max(observations[1].values())<=0:
                    finding = value
                observations.append(value)
        session.check()
    except Stop as error:
        status = error.level
        finding = None
        if status=="partial":
            try:
                session.check()
            except Stop as integrity:
                status = integrity.level
        if status!="partial":
            measure = None
    return dict(status=status,reads=session.reads,receipts=session.receipts,measure=measure,finding=finding)
