"""Offline research. Caller supplies trusted synthetic aggregates, never user prose."""
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
from .response_review import check, inspect_envelope


@dataclass(frozen=True)
class Group:
    revision: str
    region: str
    unit: str
    total: int
    count: int


def analyze(domain,groups):
    check(domain in ("sales","late") and len(groups)==2,"input","scope")
    a,b=groups
    check(a.revision==b.revision and bool(a.revision),"input","revision")
    check({a.region,b.region}=={"North","South"},"input","region")
    for g in groups:
        check(g.unit==("USD" if domain=="sales" else "late_shipments"),"input","unit")
        check(type(g.count) is int and g.count>0,"input","denominator")
        check(type(g.total) is int and (domain=="sales" or 0<=g.total<=g.count),"input","total")
    check(a.total!=b.total,"input","tie")
    high,low=sorted(groups,key=lambda g:g.total,reverse=True)
    delta=Fraction(high.total,high.count)-Fraction(low.total,low.count)
    sign="reverse" if delta<0 else "aligned" if delta>0 else "equal"
    facts={"total":[high.region,low.region,high.total-low.total],
           "normalized":[high.region,low.region,str(abs(delta)),sign]}
    return high,low,facts


def options(domain,intent,relation):
    check(intent in ("triage","audit"),"input","intent")
    if intent=="audit":
        return ["comparison","evidence_note"],["check_grain" if domain=="sales" else "check_sla"]
    if domain=="late":
        return ["comparison","action_note"],["review_backlog","review_rate"] if relation=="reverse" else ["review_backlog"]
    return ["comparison","action_note"],["inspect_mix","check_grain"] if relation=="reverse" else ["check_grain"]


def baseline(domain,intent,groups):
    high,low,facts=analyze(domain,groups)
    relation=facts["normalized"][-1]
    forms,actions=options(domain,intent,relation)
    return dict(domain=domain,focus=high.region,format=forms[0],action=actions[0],
                gap=facts["total"][2],relation=relation,metric="per_row" if domain=="sales" else "late_rate",
                normalized_gap=facts["normalized"][2],
                sources=["high.total","low.total","high.count","low.count"])


def proposal_body(domain,intent,groups):
    high,low,facts=analyze(domain,groups)
    forms,actions=options(domain,intent,facts["normalized"][-1])
    example=dict(domain="sales",focus="North",format="comparison",action="check_grain",
                 gap=15,relation="aligned",metric="per_row",normalized_gap="5",
                 sources=["high.total","low.total","high.count","low.count"],prose="核对每行的业务含义。")
    instruction=("Return one JSON object. Example shape only: "+json.dumps(example,ensure_ascii=False)+
      ". Compare totals and total/count independently. relation is reverse, aligned or equal. "
      "gap is high minus low as integer; normalized_gap is absolute reduced fraction string (integer if exact). "
      "metric is per_row for sales, late_rate for late. Choose a permitted action and presentation for intent. "
      "Focus on the total leader except review_rate uses the higher rate. Preserve source IDs in order. "
      "Write a short Chinese explanation in prose, distinguishing observation from suggestion. Never infer cause.")
    payload=dict(domain=domain,intent=intent,formats=forms,actions=actions,
                 high=[high.region,high.total,high.count],low=[low.region,low.total,low.count])
    return dict(messages=[dict(role="system",content=instruction),
                          dict(role="user",content=json.dumps(payload))],
                response_format={"type":"json_object"},temperature=0,model="deepseek-flash",
                thinking={"type":"disabled"},max_tokens=800,stream=False)


def compile_decision(domain,intent,groups,raw=None):
    high,low,facts=analyze(domain,groups)
    plan=baseline(domain,intent,groups)
    shadow=None
    if raw is not None:
        _,draft=inspect_envelope(raw)
        check(set(draft)==set(plan)|{"prose"},"proposal","keys")
        prose=draft.pop("prose")
        check(type(prose) is str and 0<len(prose.strip())<=600,"proposal","prose")
        shadow=sha256(prose.encode()).hexdigest()
        forms,actions=options(domain,intent,plan["relation"])
        check(draft["format"] in forms and draft["action"] in actions,"proposal","choice")
        plan.update(format=draft["format"],action=draft["action"])
        if plan["action"]=="review_rate":
            plan["focus"]=low.region
        check(type(draft["gap"]) is int and draft==plan,"proposal","semantics")
    unit="美元" if domain=="sales" else "单"
    label="总营收" if domain=="sales" else "延误订单数"
    metric="每行平均营收" if domain=="sales" else "延误率"
    word={"aligned":"更高","reverse":"更低","equal":"相同"}[plan["relation"]]
    def ratio(g):
        value=Fraction(g.total,g.count)
        return f"{value} 美元" if domain=="sales" else f"{value*100}%"
    subject=high.region if plan["relation"]!="equal" else "两地"
    summary=(f"{high.region} 的{label}比 {low.region} 多 {plan['gap']} {unit}。"
             f"{subject}的{metric}{word}（{high.region} 为 {ratio(high)}，{low.region} 为 {ratio(low)}）。")
    suggestions={"review_rate":"若目标是降低延误率，优先复核延误率较高地区的履约记录。",
                 "review_backlog":"若目标是减少延误单量，先检查延误单数较多地区的订单。",
                 "check_sla":"核对两地承诺送达时点和统计窗口是否一致。",
                 "check_grain":"先核对每行记录的含义，不能直接当成客单价。",
                 "inspect_mix":"建议按同一商品分组复核，现有数据无法确定差异原因。"}
    rows=[(g.region,g.total,g.count,ratio(g)) for g in (high,low)]
    view={"comparison":{"rows":rows,"columns":["地区",label,"行数" if domain=="sales" else "总单数",metric]},
          "action_note":{"review":plan["focus"],"objective":plan["action"]},
          "evidence_note":{"revision":high.revision,"numerators":[high.total,low.total],
                           "denominators":[high.count,low.count]}}[plan["format"]]
    return dict(plan=plan,text=summary,suggestion=suggestions[plan["action"]],view=view,
                shadow_sha=shadow,limitation="仅描述当前两地，不能推断因果。")
