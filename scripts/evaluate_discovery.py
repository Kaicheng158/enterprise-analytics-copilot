"""Offline decision policies. Scripted adapters cannot establish LLM capability."""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import runpy
from time import perf_counter
from backend.discovery.core import Catalog,explore,digest

ROOT=Path("eval/datasets/discovery-v1")
GATE=json.loads((ROOT/"gate.json").read_text())
review=runpy.run_path(str(ROOT/"oracle.py"))["review"]


def ensure(ok):
    if not ok:
        raise ValueError("discovery_evaluation_failed")


class Memory:
    def __init__(self,rows):
        self.rows=rows

    def identity(self):
        return digest(self.rows)

    def read(self,name,split,catalog):
        buckets={}
        for row in self.rows:
            group=row["group"] if split else ""
            values=buckets.setdefault(group,{})
            p=row["period"]
            values[p]=values.get(p,Fraction(0))+Fraction(row[name])
        return ({g:tuple(record[p] for p in catalog.periods if p in record)
                 for g,record in buckets.items()},digest([self.rows,name,"split" if split else "series"]))


def respond(body):
    return json.dumps(dict(model="deepseek-flash",choices=[dict(finish_reason="stop",
        message=dict(role="assistant",content=json.dumps(body)))],
        usage=dict(prompt_tokens=1000,completion_tokens=60,total_tokens=1060))).encode()


def policy(style,sizes):
    def call(raw):
        sizes.append(len(raw))
        p=json.loads(json.loads(raw)["messages"][1]["content"])
        first,second=p["metrics"]
        obs=p["observations"]
        if not obs:
            return respond(dict(probe="series",metrics=[p["required"] or first]))
        if style=="baseline":
            return respond(dict(finish=[obs[0]["id"]],layout="brief",next="none"))
        if style=="localize" and obs[0]["signal"]=="candidate":
            if len(obs)==1:
                return respond(dict(probe="split",metrics=[first]))
            lead=max(obs[1:],key=lambda x:abs(Fraction(x["delta"])))
            return respond(dict(finish=[obs[0]["id"],lead["id"]],layout="table",next="history"))
        if len(obs)==1:
            return respond(dict(probe="series",metrics=[second if obs[0]["metrics"]==[first] else first]))
        if len(obs)==2 and style!="localize":
            return respond(dict(probe="ratio",metrics=[first,second]))
        return respond(dict(finish=[o["id"] for o in obs],
                            layout="trend" if len(obs)>2 else "table",
                            next="denominator" if len(obs)>2 else "segment"))
    return call


def fixture(i,x,y):
    rows=[]
    for j,v in enumerate([11,13,10,14,12,9,12,(35,1,15)[i%3]]):
        for g in ("A","B"):
            rows.append(dict(period=f"p{j}",group=g,**{x:(v if g=="A" else 7)*(1+i),
                            y:10+j+(60 if j==7 and i%3!=1 else 0)}))
    return rows


def run():
    log=[]
    bad=0
    for i,(domain,x,y) in enumerate(GATE["domains"]):
        original=fixture(i,x,y)
        previous=None
        for mode in ("baseline","localize","normalize","permuted","required"):
            a,b=("var_a","var_b") if mode=="permuted" else (x,y)
            rows=original if mode!="permuted" else [
                dict(period=r["period"],group=r["group"],var_a=r[x],var_b=r[y]) for r in original[::-1]]
            units={a:"events",b:"exposure"}
            periods=tuple(sorted({r["period"] for r in rows}))
            objective=b if mode=="required" else None
            catalog=Catalog(periods,tuple(units.items()),((a,b),),objective)
            sizes=[]
            q=f"Which changes warrant investigation in {domain}?"
            start=perf_counter()
            result=explore(q,catalog,Memory(rows),policy(mode,sizes))
            elapsed=round(1000*(perf_counter()-start),3)
            metrics=review(rows,periods,units,objective,result,q)
            values=[(c["kind"],c["before"],c["after"],c["direction"]) for c in result["claims"]]
            if mode=="normalize":
                previous=values
            if mode=="permuted":
                ensure(values==previous)
            for field,invalid in (("after","999999"),("direction","bad"),("receipts",["forged"]),
                                  ("unit","wrong"),("signal","wrong")):
                changed=deepcopy(result)
                changed["claims"][0][field]=invalid
                try:
                    review(rows,periods,units,objective,changed,q)
                except ValueError:
                    bad+=1
                else:
                    raise ValueError("false acceptance")
            log.append(dict(domain=domain,mode=mode,elapsed_ms=elapsed,max_bytes=max(sizes),
                            requests=len(sizes),metrics=metrics,result=result))
    ensure(len(log)==30 and bad==150)
    return dict(paid=0,independent_mutations=bad,trials=log)


if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
