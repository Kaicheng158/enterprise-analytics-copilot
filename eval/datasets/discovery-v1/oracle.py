"""Independent verifier from original synthetic cells; no app imports."""
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import json


def sha(x):
    return sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def ensure(test):
    if not test:
        raise ValueError("independent_check")


def middle(seq):
    seq=sorted(seq)
    return (seq[len(seq)//2]+seq[(len(seq)-1)//2])/2


def review(rows,periods,units,objective,answer,question):
    ensure(answer["status"]=="verified" and answer["scope"]==sha(rows))
    steps=answer["trace"]
    ensure(2<=len(steps)<=4 and "probe" not in steps[-1])
    observations={}
    read={}
    probes=set()
    for i,step in enumerate(steps[:-1],1):
        name,*extra=step["metrics"]
        action=step["probe"]
        key=(action,name,*extra)
        ensure(key not in probes and step["turn"]==i and name in units)
        probes.add(key)
        if action=="ratio":
            den,=extra
            ensure((name,den)==tuple(units) and name in read and den in read)
            ids=[read[name],read[den]]
            refs=[observations[k][0]["receipts"][0] for k in ids]
            left,right=[observations[k][1] for k in ids]
            points={"":[l/r for l,r in zip(left,right,strict=True)]}
            unit=units[name]+"/"+units[den]
        else:
            ensure(not extra and action in ("series","split"))
            ids=[]
            unit=units[name]
            points={}
            groups=sorted(set(row["group"] for row in rows)) if action=="split" else [""]
            for g in groups:
                points[g]=[sum(Fraction(row[name]) for row in rows if row["period"]==p
                               and (not g or g==row["group"])) for p in periods]
            refs=[sha([rows,name,action])]
            ensure(step["receipt"]==refs[0])
        for ident,(group,values) in zip(step["results"],points.items(),strict=True):
            d=values[-1]-values[-2]
            signal="insufficient_history"
            score=None
            if len(values)>=8:
                center=middle(values[:-1])
                dev=middle([abs(v-center) for v in values[:-1]])
                signal="zero_dispersion"
                if dev:
                    score=Fraction(1349,2000)*(values[-1]-center)/dev
                    signal="candidate" if abs(score)*2>7 else "within_threshold"
            claim=dict(kind=action,metrics=[name]+extra,unit=unit,segment=group,parents=ids,receipts=refs,
                       before=str(values[-2]),after=str(values[-1]),delta=str(d),
                       direction="flat" if not d else "down" if d<0 else "up",
                       signal=signal,score=str(score) if score is not None else None)
            ensure(ident==sha([sha(rows),question,periods,claim])[:20])
            observations[ident]=(dict(id=ident,**claim),values)
            if action=="series":
                read[name]=ident
    claims=answer["claims"]
    ensure(1<=len(claims)<=4 and len({c["id"] for c in claims})==len(claims))
    if objective:
        ensure(any(c["id"]==read.get(objective) for c in claims))
    view=answer["view"]
    ensure(view["layout"] in ("brief","table","trend"))
    for j,claim in enumerate(claims):
        truth,values=observations[claim["id"]]
        ensure(truth==claim)
        if view["layout"]=="trend":
            panel=view["panels"][j]
            ensure(panel["id"]==claim["id"] and panel["unit"]==claim["unit"]
                   and panel["points"]==[str(x) for x in values])
        elif view["layout"]=="table":
            ensure(all(view["rows"][j][k]==claim[k] for k in ("id","unit","before","after","delta")))
        else:
            ensure(f"从 {values[-2]} 到 {values[-1]} {claim['unit']}" in view["summary"])
    expected=[[l["id"],r["id"]] for i,l in enumerate(claims) for r in claims[i+1:]
              if l["segment"]==r["segment"] and Fraction(l["delta"])*Fraction(r["delta"])<0]
    ensure(expected==[item["ids"] for item in view["contrasts"]])
    return dict(claims=len(claims),probes=len(probes),reads=sum(k[0]!="ratio" for k in probes),
                candidates=sum(c["signal"]=="candidate" for c in claims),contrasts=len(expected))
