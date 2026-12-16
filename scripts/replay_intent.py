"""Read-only regression. Reuse public v1 outputs, never load private labels."""
from datetime import date
import json

from backend.discovery.core import Catalog
from backend.discovery.dialogue import InvestigationDialogue
from scripts.assess_intent import ROOT, bundle, check, fingerprint
from scripts.intent_runner import Observed, run


def interactive(data, arm):
    source = Observed(data["rows"])
    catalog = Catalog(tuple(data["periods"]), tuple(data["units"].items()),
                      tuple(map(tuple, data["pairs"])), allow_mix=True)
    dialogue = InvestigationDialogue(catalog, data["terms"], source,
                                     lambda: date.fromisoformat(data["as_of"]), policy=arm)
    report = dialogue.start(data["question"])
    for key in ("ticket", "question", "options", "lines", "restate"):
        report.pop(key, None)
    return dict(answer=report, reads=source.log)


def main():
    data = bundle()
    check(json.loads((ROOT/"committed.json").read_text()) ==
          {k: fingerprint(ROOT/k) for k in ("outputs.json", "runtime.json")})
    records = json.loads((ROOT/"outputs.json").read_text())
    checked = 0
    for (index, arm, _), expected in zip(data["order"], records, strict=True):
        case = data["cases"][index]
        actual = run(case, arm)
        actual.pop("us")
        expected.pop("us")
        check(json.loads(json.dumps(actual)) == expected)
        if arm != "literal":
            check(json.loads(json.dumps(interactive(case, arm))) == expected)
            checked += 1
    check(len(records) == 756 and checked == 504)
    print("Frozen replay 756/756 excluding timing. Dialogue first-turn decisions and reads 504/504.")


if __name__ == "__main__":
    main()
