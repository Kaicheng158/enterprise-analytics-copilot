"""Generate balanced and imbalanced populations without an application dataset dependency."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
from backend.discovery.core import Catalog,explore
from scripts.evaluate_discovery import Memory,respond,ensure

ROOT=Path("eval/datasets/mix-v1")
audit=runpy.run_path(str(ROOT/"oracle.py"))["audit"]


def fixture(n,length,kind):
    rows=[]
    for i in range(length):
        for j in range(n):
            last=i==length-1
            rate=10+20*j
            shifts=(5,-5,5,0,5 if j%2 else -5)
            heavy=(0 if last else n-1) if kind!=1 else (n-1 if last else 0)
            size=10 if j==heavy and kind!=2 else 1
            rows.append(dict(group=f"s{j}",period=str(i),exposure=size*100,
                             events=size*(rate+(shifts[kind] if last else 0))))
    return rows


def scripted(order,sizes):
    def call(raw):
        sizes.append(len(raw))
        obs=json.loads(json.loads(raw)["messages"][1]["content"])["observations"]
        seen={o["metrics"][0] for o in obs if o["kind"]=="split"}
        for field in order:
            if field not in seen:
                return respond(dict(probe="split",metrics=[field]))
        if obs[-1]["kind"]!="mix":
            return respond(dict(probe="mix",metrics=["events","exposure"]))
        return respond(dict(finish=[obs[-1]["id"]],layout="table",next="denominator"))
    return call


def trial(rows,length,reverse=False,enabled=True):
    periods=tuple(map(str,range(length)))
    catalog=Catalog(periods,(("events","hits"),("exposure","samples")),
                    (("events","exposure"),),allow_mix=enabled)
    order=["events","exposure"]
    sizes=[]
    result=explore("Why did the pooled rate change?",catalog,Memory(rows),
                   scripted(order[::-1] if reverse else order,sizes))
    return result,periods,max(sizes)


def run():
    log=[]
    for n in (2,3,4):
        for length in (2,5,9):
            for kind in range(5):
                standard=fixture(n,length,kind)
                previous=None
                for rev in (False,True):
                    rows=standard[::-1] if rev else standard
                    result,periods,size=trial(rows,length,rev)
                    check,biased=audit(rows,periods,result)
                    ensure(check==(kind in (0,1)))
                    detail=result["claims"][0]["decomposition"]
                    if rev:
                        ensure(detail==previous)
                    previous=detail
                    for fault in ("receipt","weight","reversal"):
                        bad=deepcopy(result)
                        claim=bad["claims"][0]
                        if fault=="receipt":
                            claim["receipts"][0]="bad"
                        if fault=="weight":
                            claim["decomposition"]["within"]="999"
                        if fault=="reversal":
                            claim["decomposition"]["reversal"]=not check
                        try:
                            audit(rows,periods,bad)
                        except ValueError:
                            continue
                        raise ValueError("missed_fault")
                    log.append(dict(groups=n,periods=length,mechanism=kind,swapped=rev,
                                    reversal=check,naive_error=biased,max_bytes=size,
                                    within=detail["within"],composition=detail["composition"]))
    ensure(len(log)==90)
    return dict(attempts=len(log),faults=3*len(log),paid=0,results=log)


if __name__=="__main__":
    print(json.dumps(run(),indent=2))
