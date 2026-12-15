"""Offline wire rehearsal only. Never reads credentials or opens a network connection."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from backend.synthesis.insight import contract, decode, request_body

ROOT = Path("eval/datasets")
HERE = ROOT / "insight-v1"


def verify(condition):
    if not condition:
        raise ValueError("insight_preflight_failed")


def sample(groups):
    rows = [(sum(map(Decimal,values)),name,len(values))
            for values,name in zip(groups,("North","South"),strict=True)]
    records = []
    for label,(total,name,n) in zip(("high","low"),sorted(rows,reverse=True)):
        for metric,value in (("rank",total),("sum",total),("average",total/n)):
            records.append(dict(id=label+"."+metric,region=name,value=str(value),unit="USD"))
    return records


def rehearse():
    policy = json.loads((HERE/"proposal.json").read_text())
    verify(policy["authorized"] is False and policy["transport"]=="offline")
    for line in (HERE/"freeze.sha256").read_text().splitlines():
        checksum,name = line.split()
        verify(sha256((HERE/name).read_bytes()).hexdigest()==checksum)
    for name,checksum in json.loads((ROOT/"extended-live-v1/freeze.json").read_text()).items():
        verify(sha256(Path(name).read_bytes()).hexdigest()==checksum)
    money = policy["micro_usd"]
    ledger = (ROOT/"dynamic-acceptance-budget-20261213.jsonl").read_text().splitlines()
    verify(json.loads(ledger[-1])["total_reserved_microusd"]==money["carry"])
    ceiling = (money["input_per_million"]*policy["input_limit"]+
               money["output_per_million"]*policy["output_limit"])/1_000_000
    verify(ceiling<=money["reserve"] and money["carry"]+policy["calls"]*money["reserve"]
           ==money["requested_limit"])
    try:
        contract(sample([[5],[2,3]]),"brief","tie")
    except ValueError:
        pass
    else:
        raise AssertionError("equal totals accepted")
    results = []
    for round_id in range(policy["repeat"]):
        names = list(policy["cases"])
        if round_id == 1:
            names.reverse()
        if round_id == 2:
            names = names[3:]+names[:3]
        for name in names:
            groups = policy["cases"][name]
            records = sample(groups)
            for task in policy["tasks"]:
                token = sha256(f"{round_id}/{name}/{task}".encode()).hexdigest()
                body = request_body(records,task,token)
                wire = json.loads(body)
                verify(wire["model"]==policy["model"] and wire["max_tokens"]==policy["output_limit"])
                expected = contract(records,task,token)
                # Independent arithmetic over fixture groups, without reading expected fields.
                x,y = sorted(groups,key=sum,reverse=True)
                sign = sum(x)*len(y)-sum(y)*len(x)
                draft = dict(token=token,gap=str(sum(x)-sum(y)),
                             format=dict(brief="short",diagnose="report",compare="chart")[task],
                             relation="lower" if sign<0 else "higher" if sign>0 else "equal",
                             lead="contrast" if sign<0 else "gap",
                             citations=["high.rank","high.sum","high.average","low.rank","low.sum","low.average"])
                def simulated(candidate,finish="stop"):
                    msg=dict(role="assistant",content=json.dumps(candidate))
                    raw=json.dumps(dict(model=wire["model"],choices=[dict(message=msg,finish_reason=finish)],
                        usage=dict(prompt_tokens=6000,completion_tokens=800,total_tokens=6800))).encode()
                    return decode(raw,expected)
                verify(simulated(draft)["draft"]==draft)
                for edit in (dict(citations=[]),dict(gap="-"+draft["gap"]),dict(relation="per_order"),
                             dict(cause="marketing"),dict(token="old"),None):
                    try:
                        simulated(dict(draft,**edit)) if edit else simulated(draft,"length")
                    except ValueError:
                        continue
                    raise AssertionError("invalid output accepted")
                results.append(dict(case=name,task=task,repetition=round_id+1,bytes=len(body),
                                    request_sha256=sha256(body).hexdigest()))
    verify(len(results)==len({r["request_sha256"] for r in results})==policy["calls"]==54)
    return dict(scope="offline synthetic HTTP envelopes only",paid_calls=0,denied_mutations=6*len(results),
                denied_total_tie=True,peak_micro_usd_per_request=ceiling,results=results)


if __name__ == "__main__":
    print(json.dumps(rehearse(),indent=2))
