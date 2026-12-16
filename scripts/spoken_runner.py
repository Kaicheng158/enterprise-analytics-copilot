"""Local synthetic evidence only. Accept no oracle labels or case identifiers."""
from datetime import date
import json
import sys
from time import perf_counter_ns, monotonic

from backend.discovery.core import Catalog
from backend.discovery.decision import Target
from backend.discovery.joint import JointDialogue
from backend.discovery.targets import Capacity
from backend.discovery.conversion import Effort
from backend.discovery.spoken import SpokenDialogue
from scripts.intent_runner import Observed


def session(data, mode="candidate", *, clock=monotonic, fixed_upstream=None):
    source = Observed(data["rows"])
    fields = tuple(data["pair"])
    periods = tuple(data["periods"])
    catalog = Catalog(periods,tuple((k,"count") for k in data["terms"]),(fields,),allow_mix=True)
    policy = Target(source.identity(),fields,periods,*data["target"]) if data["target"] else None
    args = (catalog,data["terms"],source,lambda:date.fromisoformat(data["as_of"]))
    limit = Capacity(policy,data["capacity"]) if policy and data.get("capacity") else None
    dialogue = dict(baseline=JointDialogue,rule=SpokenDialogue,fixed=SpokenDialogue,candidate=SpokenDialogue)[mode]
    options = {} if mode=="baseline" else dict(
        fixed=mode=="fixed" if fixed_upstream is None else fixed_upstream,fixed_check=mode=="fixed" and fixed_upstream is None,
        full_scan=mode=="fixed" and fixed_upstream is None,full_joint=mode=="fixed",carry=mode!="rule")
    rates = Effort(policy,*data["effort"]) if policy and data.get("effort") else None
    return dialogue(*args,clock=clock,target=policy,capacity=limit,effort=rates,**options),source


def run(data,mode):
    start = perf_counter_ns()
    now = 0
    # Hold the upstream investigation constant when measuring verification work.
    dialogue,source = session(data,mode,clock=lambda:now,fixed_upstream=False)
    answers,counts = [],[]
    for action,text in data["turns"]:
        if action=="expiry":
            now += 300
        if action=="revoke":
            source.identity = lambda:"revoked"
        answers.append(dialogue.start(text))
        counts.append(len(source.log))
    return dict(answers=answers,reads=source.log,counts=counts,us=(perf_counter_ns()-start)//1000)


if __name__=="__main__":
    for line in sys.stdin:
        try:
            print(json.dumps(run(**json.loads(line)),ensure_ascii=False))
        except Exception as exc:
            print(json.dumps(dict(error=type(exc).__name__)))
