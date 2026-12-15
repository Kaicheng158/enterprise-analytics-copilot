"""Offline, compare two policies and quarantined prose on identical inputs."""
from fractions import Fraction
import json
from pathlib import Path

from backend.synthesis.decision_lab import Group, compile_decision, proposal_body


def run():
    policy=json.loads(Path("eval/datasets/insight-research-v2/proposal.json").read_text())
    rows=[]
    for domain in ("sales","late"):
        for index,(a,n,b,m) in enumerate(policy[domain]):
            unit="USD" if domain=="sales" else "late_shipments"
            data=[Group("fixture","North",unit,a,n),Group("fixture","South",unit,b,m)]
            high,low=("North","South") if a>b else ("South","North")
            cross=(a*m-b*n)*(a-b)
            relation="reverse" if cross<0 else "equal" if cross==0 else "aligned"
            for intent in policy["intents"]:
                if intent=="audit":
                    choice="check_grain" if domain=="sales" else "check_sla"
                elif domain=="late":
                    choice="review_rate" if cross<0 else "review_backlog"
                else:
                    choice="inspect_mix" if cross<0 else "check_grain"
                expected=dict(domain=domain,focus=low if choice=="review_rate" else high,
                    format="action_note" if intent=="triage" else "evidence_note",action=choice,
                    gap=abs(a-b),relation=relation,metric="per_row" if domain=="sales" else "late_rate",
                    normalized_gap=str(Fraction(abs(a*m-b*n),n*m)),
                    sources=["high.total","low.total","high.count","low.count"])
                draft=dict(expected,prose="UNVERIFIED_CAUSE")
                envelope=dict(model="deepseek-flash",choices=[dict(finish_reason="stop",
                    message=dict(role="assistant",content=json.dumps(draft)))],
                    usage=dict(prompt_tokens=6000,completion_tokens=800,total_tokens=6800))
                raw=json.dumps(envelope).encode()
                size=len(json.dumps(proposal_body(domain,intent,data)).encode())
                default=compile_decision(domain,intent,data)
                experiment=compile_decision(domain,intent,data,raw)
                if (experiment["plan"]!=expected or size>3000 or "UNVERIFIED_CAUSE" in str(experiment)
                        or experiment["text"]!=default["text"]):
                    raise ValueError("offline_decision_mismatch")
                rows.append(dict(domain=domain,fixture=index,intent=intent,relation=relation,bytes=size,
                    changed_focus=default["plan"]["focus"]!=expected["focus"],example=experiment["text"]))
    if len(rows)*policy["repeats"]!=policy["requests"] or (
        policy["prior_reserved_micro_usd"]+policy["requests"]*policy["per_request_micro_usd"]
        !=policy["proposed_cap_micro_usd"]):
        raise ValueError("budget_mismatch")
    return dict(offline_cases=len(rows),paid_calls=0,source="scripted choices",results=rows)


if __name__=="__main__":
    print(json.dumps(run(),ensure_ascii=False,indent=2))
