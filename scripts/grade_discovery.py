"""Offline acceptance replay and proposal arithmetic. No network or credentials."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from scripts.evaluate_discovery import GATE,ROOT,ensure,fixture,review


def grade(trial):
    answer=trial["result"]
    # A case-level result never authorizes another real call.
    if answer.get("status")!="verified":
        if any(k in answer for k in ("claims","view")):
            return "abort"
        return {"abort":"abort","clarify":"clarify","quarantine":"quarantine"}.get(
            answer.get("status"),"quarantine")
    i=next(j for j,row in enumerate(GATE["domains"]) if row[0]==trial["domain"])
    domain,x,y=GATE["domains"][i]
    rows=fixture(i,x,y)
    if trial["mode"]=="permuted":
        rows=[dict(period=r["period"],group=r["group"],var_a=r[x],var_b=r[y]) for r in rows[::-1]]
        x,y="var_a","var_b"
    objective=y if trial["mode"]=="required" else None
    try:
        metrics=review(rows,tuple(sorted({r["period"] for r in rows})),{x:"events",y:"exposure"},
                       objective,answer,f"Which changes warrant investigation in {domain}?")
    except (LookupError,TypeError,ValueError,ArithmeticError):
        return "abort"
    return dict(status="supported",visible=metrics["claims"],cost_reads=metrics["reads"],
                breadth=len({c["kind"] for c in answer["claims"]}),
                layout=answer["view"]["layout"],followup=answer["followup"])


def main():
    trials=json.loads((ROOT/"observations.json").read_text())["trials"]
    results=[grade(t) for t in trials]
    ensure(len(results)==30 and all(r["status"]=="supported" for r in results))
    for t in trials:
        bad=deepcopy(t)
        bad["result"]["claims"][0]["after"]="fabricated"
        ensure(grade(bad)=="abort")
    for level in ("clarify","quarantine","abort"):
        ensure(grade({"result":dict(status=level)})==level)
        ensure(grade({"result":dict(status=level,view={})})=="abort")
    policy=json.loads((ROOT/"proposal.json").read_text())
    ensure(policy["authorized"] is False)
    trials_count=len(policy["domains"])*len(policy["tasks"])*policy["repeats"]
    calls=trials_count*policy["max_turns"]
    peak=sum(n*r for n,r in zip((policy["input_tokens"],policy["output_tokens"]),
                                 policy["peak_micro_usd_per_million"],strict=True))/1000000
    reserve=policy["reserve_micro_usd"]
    total=policy["prior_micro_usd"]+calls*reserve
    history=json.loads((ROOT.parent/"decision-live-v2/summary.json").read_text())
    ensure(history["reserved"]==policy["prior_micro_usd"] and peak<=reserve
           and calls==policy["max_requests"] and total==policy["proposed_limit_micro_usd"])
    print(json.dumps(dict(offline_replay=len(results),rejected_mutants=len(trials),
                    layouts=Counter(r["layout"] for r in results),paid_calls=0,
                    proposed_tasks=trials_count,proposed_calls=calls,peak_micro_usd=peak,
                    ceiling_micro_usd=total),sort_keys=True))


if __name__=="__main__":
    main()
