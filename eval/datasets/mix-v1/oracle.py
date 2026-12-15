"""Recompute with integer cross-products and a separate weighted-change formula."""
from fractions import Fraction as Q
from hashlib import sha256
import json


def digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def expect(condition):
    if not condition:
        raise ValueError("mix_review")


def audit(rows,periods,result):
    expect(result["status"]=="verified")
    claim,=result["claims"]
    expect(claim["kind"]=="mix" and claim["metrics"]==["events","exposure"]
           and claim["unit"]=="hits/samples")
    trace=result["trace"]
    expect([s.get("probe") for s in trace]==["split","split","mix",None])
    steps={e["metrics"][0]:e for e in trace[:2]}
    refs=[digest([rows,k,"split"]) for k in ("events","exposure")]
    expect(claim["receipts"]==refs and [steps[k]["receipt"] for k in ("events","exposure")]==refs)
    expect(claim["parents"]==steps["events"]["results"]+steps["exposure"]["results"])
    detail=claim["decomposition"]
    labels=sorted({r["group"] for r in rows})
    def get(p,key):
        return [sum(r[key] for r in rows if r["period"]==p and r["group"]==g) for g in labels]
    a,b=[get(p,"events") for p in periods[-2:]]
    m,n=[get(p,"exposure") for p in periods[-2:]]
    change=Q(sum(b),sum(n))-Q(sum(a),sum(m))
    change_mix=sum((Q(y,sum(n))-Q(x,sum(m)))*Q(v,y) for x,y,v in zip(m,n,b))
    overall_sign=sum(b)*sum(m)-sum(a)*sum(n)
    rev=all((v*x-u*y)*overall_sign<0 for u,v,x,y in zip(a,b,m,n))
    expect(Q(claim["before"])==Q(sum(a),sum(m)) and Q(claim["after"])==Q(sum(b),sum(n))
           and Q(claim["delta"])==change and detail["reversal"]==rev)
    expect(Q(detail["within"])==change-change_mix and Q(detail["composition"])==change_mix
           and Q(detail["standardized"])==Q(sum(b),sum(n))-change_mix)
    for k,u,v,x,y,rec in zip(labels,a,b,m,n,detail["groups"],strict=True):
        expect(rec==dict(segment=k,before=str(Q(u,x)),after=str(Q(v,y)),delta=str(Q(v,y)-Q(u,x)),
                         old_share=str(Q(x,sum(m))),new_share=str(Q(y,sum(n)))))
    panel,=result["view"]["decompositions"]
    expect(all(panel[k]==v for k,v in detail.items()) and panel["id"]==claim["id"])
    naive=sum(Q(v,y)-Q(u,x) for u,v,x,y in zip(a,b,m,n))/len(labels)
    return rev,naive!=change
