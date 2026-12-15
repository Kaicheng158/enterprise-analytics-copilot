"""Private response replay. Emit only aggregate metrics and bounded review codes."""
from collections import Counter
import json
from math import ceil
from statistics import median

from backend.synthesis.objective_review import flags,objective_plan
from backend.synthesis.decision_lab import baseline
from backend.synthesis.response_review import inspect_envelope,check
from scripts.decision_trials import groups,oracle,schedule
from scripts.run_decision_trials import PUBLIC,NAME,git,digest,verify,Path


def report(folder):
    summary=verify(PUBLIC)
    check(digest(folder/"events.jsonl")==digest(PUBLIC),"audit","copy")
    replies=[json.loads(line) for line in PUBLIC.read_text().splitlines()][2::2]
    check(len(replies)==summary["calls"],"audit","response_count")
    rows=[]
    for i,(reply,item) in enumerate(zip(replies,schedule()),1):
        path=folder/f"{i:02}.bin"
        check(digest(path)==reply["response"],"audit","response")
        env,draft=inspect_envelope(path.read_bytes())
        slot=item["slot"]
        d,_,intent,_=slot
        data=groups(slot)
        rule=objective_plan(d,intent,data,"verify" if intent=="audit" else
                            "reduce_rate" if d=="late" else "inspect_ranking")
        base=baseline(d,intent,data)
        expected=oracle(slot)
        check(all(rule[k]==v for k,v in expected.items()),"audit","policy")
        diff=[key for key in expected if draft.get(key)!=expected[key]]
        check((not diff)==(reply["state"]=="passed"),"audit","outcome")
        issues=flags(draft["prose"],expected["relation"])
        rows.append(dict(index=i,differences=diff,review=issues,
                         same_base_action=draft["action"]==base["action"],
                         same_base_focus=draft["focus"]==base["focus"],
                         same_base_layout=draft["format"]==base["format"],
                         goal_match=draft["action"]==rule["action"] and draft["focus"]==rule["focus"]))
    times=sorted(event["seconds"] for event in replies)
    summary.update(rows=rows,latency_median=median(times),latency_p95=times[ceil(.95*len(times))-1],
                   tokens=[sum(r["usage"][i] for r in replies) for i in (0,1)],
                   peak_per_structured_success=summary["peak_estimate_usd"]/summary["passed"]
                   if summary["passed"] else None,
                   flags=dict(Counter(flag for row in rows for flag in row["review"])))
    return summary


if __name__=="__main__":
    print(json.dumps(report(Path(git("rev-parse","--git-common-dir"))/NAME),indent=2))
