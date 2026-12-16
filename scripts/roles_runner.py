"""Run a public dialogue without assessment keys or direct access to the oracle."""
from datetime import date
import json
import sys
from time import perf_counter_ns

from backend.discovery.core import Catalog
from backend.discovery.dialogue import InvestigationDialogue
from scripts.intent_runner import Observed


def run(data, policy):
    source = Observed(data["rows"])
    catalog = Catalog(tuple(data["periods"]), tuple((k, "count") for k in data["terms"]),
                      tuple(map(tuple, data["pairs"])), allow_mix=True)
    dialogue = InvestigationDialogue(catalog, data["terms"], source,
                                     lambda: date.fromisoformat(data["as_of"]), policy=policy)
    trace = []
    ticket = None
    start = perf_counter_ns()
    for action, text in data["turns"]:
        offset = len(source.log)
        report = dialogue.start(text) if action == "start" else dialogue.reply(ticket, text)
        token = report.pop("ticket", None)
        if token and not trace:
            ticket = token
        trace.append(dict(answer=report, offered=bool(token), reads=source.log[offset:]))
    return dict(turns=trace, us=(perf_counter_ns()-start)//1000)


if __name__ == "__main__":
    for line in sys.stdin:
        try:
            print(json.dumps(run(**json.loads(line)), ensure_ascii=False))
        except Exception as error:
            print(json.dumps(dict(error=type(error).__name__)))
