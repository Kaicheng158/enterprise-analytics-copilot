"""Synthetic stdin adapter without labels, evaluators or sample metadata."""
from datetime import date
import json
import sys
from time import perf_counter_ns

from backend.discovery.core import Catalog
from backend.discovery.decision import DecisionDialogue, Target
from scripts.intent_runner import Observed


def session(data, mode="adaptive"):
    source = Observed(data["rows"])
    fields = tuple(data["pair"])
    periods = tuple(data["periods"])
    catalog = Catalog(periods,tuple((k,"count") for k in fields),(fields,),allow_mix=True)
    policy = Target(source.identity(),fields,periods,*data["target"]) if data["target"] else None
    dialogue = DecisionDialogue(catalog,data["terms"],source,lambda: date.fromisoformat(data["as_of"]),
                                mode=mode,target=policy)
    return dialogue,source


def run(data, mode):
    start = perf_counter_ns()
    dialogue,source = session(data, mode)
    answers, counts = [], []
    for _,text in data["turns"]:
        answers.append(dialogue.start(text))
        counts.append(len(source.log))
    return dict(answers=answers,counts=counts,reads=source.log,us=(perf_counter_ns()-start)//1000)


if __name__=="__main__":
    for line in sys.stdin:
        try:
            print(json.dumps(run(**json.loads(line)),ensure_ascii=False))
        except Exception as exc:
            print(json.dumps(dict(error=type(exc).__name__)))
