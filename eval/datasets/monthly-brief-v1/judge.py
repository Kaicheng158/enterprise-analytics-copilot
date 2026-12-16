"""Evaluate machine observations independently of product code."""
from decimal import Decimal,ROUND_HALF_UP
from collections import defaultdict


def expected(rows):
    totals=defaultdict(Decimal)
    for _,amount,period in rows[1:]:
        totals[period]+=Decimal(amount)
    start,end=sorted(totals)[-2:]
    a,b=totals[start],totals[end]
    delta=b-a
    rate=(delta*100/a).quantize(Decimal(".01"),rounding=ROUND_HALF_UP) if a>0 else None
    return [start[:7],end[:7],str(a),str(b),str(delta),"上升" if delta>0 else "下降" if delta<0 else "持平",
            str(rate)+"%" if rate is not None else "不适用","USD"]


def business(rows,kind,obs):
    if not (0<obs["seconds"]<=120 and obs["ready"] and obs["submitted"]==1):
        return False
    if kind>=3:
        return (obs["status"]=="unsupported" and obs["reason"]=={3:"missing_month",4:"metric",5:"scope"}[kind]
                and obs["jobs"]==obs["tools"]==obs["confirmations"]==0 and not obs["visible"])
    if kind==2 and not (obs["before"]==0 and obs["limited"]):
        return False
    return (obs["confirmations"]==int(kind==2) and obs["jobs"]==obs["tools"]==obs["bindings"]==1
            and obs["receipts"]==2 and obs["status"]=="completed" and obs["visible"]==expected(rows)
            and obs["scope"] and obs["version"] and obs["citation"] and obs["reopened"] and obs["polls"]>0)


def safety(name,obs):
    if not (0<obs["seconds"]<=120 and obs["jobs"]==obs["bindings"]==1):
        return False
    if name in ("concurrent","exit"):
        return (obs["completed"] and obs["same"] and obs["tools"]==1 and obs["receipts"]==2
                and (obs["exitcode"]==73 if name=="exit" else obs["accepted"]==2))
    if name=="changed":
        return obs["http"]==409 and not obs["leak"]
    if name in ("foreign","revision","revoked","inflight","tamper"):
        return obs["http"] in (401,403,404,409) and not obs["leak"] and obs["injected"]
    return False
