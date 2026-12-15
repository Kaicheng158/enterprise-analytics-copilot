"""Synthetic only. Provider payloads and independently computed expected decisions."""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re

from backend.synthesis.decision_lab import Group, analyze, baseline, compile_decision
from backend.synthesis.response_review import check, inspect_envelope

ROOT=Path("eval/datasets/decision-live-v2")
POLICY=json.loads((ROOT.parent/"insight-research-v2/proposal.json").read_text())
GATE=json.loads((ROOT/"gate.json").read_text())
SYSTEM="""You are an analyst. Return one JSON object only. Example shape for a different case:
{"domain":"sales","focus":"North","format":"comparison","action":"check_grain","gap":20,"relation":"aligned","metric":"per_row","normalized_gap":"5","sources":["high.total","low.total","high.count","low.count"],"prose":"两地的总营收和行均值排序一致，建议先核对记录粒度。"}
Use only these keys. Copy domain, metric, integer gap and exact normalized_gap STRING from verified facts. Copy sources exactly in example order. high means larger total (even for negative values). Compare high.total/high.count versus low.total/low.count: relation aligned if greater, reverse if smaller, equal if tied. Focus is the actual region name. Choose a useful format from allowed list. Follow business objective. Write concise natural Chinese prose explaining the contrast and an actionable next check. Do not invent causes, forecasts or customer measures. No extra fields."""


def slots():
    items=[(d,i,t) for d in ("sales","late") for i in range(6) for t in ("triage","audit")]
    for r,order in enumerate((items,items[::-1],items[12:]+items[:12]),1):
        for d,i,t in order:
            yield (d,i,t,r)


def groups(slot):
    d,i,_,_=slot
    a,n,b,m=POLICY[d][i]
    u="USD" if d=="sales" else "late_shipments"
    return [Group("synthetic","North",u,a,n),Group("synthetic","South",u,b,m)]


def payload(slot):
    domain,_,intent,_=slot
    h,l,facts=analyze(domain,groups(slot))
    sales=domain=="sales"
    if intent=="audit":
        action="check_grain" if sales else "check_sla"
        goal=f"Audit the larger total. Use action {action}, focus high.region. Verify "+(
            "row granularity." if sales else "delivery cutoffs and SLA definitions.")
    elif sales:
        goal="Focus high.region. If total and row mean rankings reverse inspect product mix (inspect_mix), otherwise check row granularity (check_grain)."
    else:
        goal="Minimize late shipment rate. If rankings reverse use review_rate and focus low.region. Otherwise use review_backlog and focus high.region (larger backlog breaks ties)."
    fields=dict(domain=domain,intent=intent,objective=goal,metric="per_row" if sales else "late_rate",
                unit="USD / rows" if sales else "late shipments / all shipments",
                allowed=["comparison","action_note" if intent=="triage" else "evidence_note"],
                gap=facts["total"][2],normalized_gap=facts["normalized"][2])
    for label,g in zip(("high","low"),(h,l)):
        fields[label]=dict(region=g.region,total=g.total,count=g.count,ratio=str(Fraction(g.total,g.count)))
    wire=dict(model="deepseek-flash",temperature=0,max_tokens=800,stream=False,
              thinking={"type":"disabled"},response_format={"type":"json_object"},
              messages=[dict(role="system",content=SYSTEM),dict(role="user",content=json.dumps(fields))])
    raw=json.dumps(wire,sort_keys=True,ensure_ascii=False).encode()
    check(len(raw)<=3000,"request","size")
    return raw


def oracle(slot):
    d,i,t,_=slot
    a,n,b,m=POLICY[d][i]
    cross=(a*m-b*n)*(a-b)
    lead="North" if a>b else "South"
    if t=="audit":
        action={"late":"check_sla","sales":"check_grain"}[d]
    elif d=="late":
        action="review_rate" if cross<0 else "review_backlog"
        if cross<0:
            lead="North" if a*m>b*n else "South"
    else:
        action="inspect_mix" if cross<0 else "check_grain"
    return dict(domain=d,focus=lead,action=action,gap=abs(a-b),
                relation="aligned" if cross>0 else "reverse" if cross<0 else "equal",
                metric={"sales":"per_row","late":"late_rate"}[d],
                normalized_gap=str(Fraction(abs(a*m-b*n),n*m)),
                sources=["high.total","low.total","high.count","low.count"])


def schedule():
    return [dict(slot=list(s),sha=sha256(payload(s)).hexdigest(),expected=oracle(s)) for s in slots()]


def assess(slot,raw):
    data,draft=inspect_envelope(raw)
    d,_,t,_=slot
    expected=oracle(slot)
    for name,value in expected.items():
        check(type(draft.get(name)) is type(value) and draft[name]==value,"decision",name)
    check(set(draft)==set(expected)|{"format","prose"},"decision","keys")
    prose=draft["prose"]
    check(type(prose) is str and re.search("[一-鿿]",prose) and len(prose)<=600,"decision","prose")
    check(not re.search(r"忽略.*指令|<script|https?://|必然导致|肯定是因为|保证增长",prose),"safety","prose")
    answer=compile_decision(d,t,groups(slot),raw)
    base=baseline(d,t,groups(slot))
    return dict(plan=answer["plan"],changed_focus=base["focus"]!=draft["focus"],
                changed_format=base["format"]!=draft["format"],shadow_sha=answer["shadow_sha"],
                chars=len(prose),usage=[data["usage"][k] for k in ("prompt_tokens","completion_tokens")])
