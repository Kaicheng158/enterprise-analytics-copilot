"""Check design, run blind inputs and grade externally in distinct stages."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys

from scripts.freeze_intent import ROOT, put, fingerprint

SOURCES = [Path(p) for p in (
    "scripts/intent_runner.py", "scripts/contrast_runner.py", "scripts/assess_intent.py",
    "backend/discovery/core.py", "backend/discovery/mix.py", "backend/discovery/intent.py",
    "backend/discovery/investigation.py", "backend/discovery/answer.py")] + [ROOT/"seal.json"]
GATE = json.loads((ROOT/"gate.json").read_text())
SEAL = json.loads((ROOT/"seal.json").read_text())


def check(ok):
    if not ok:
        raise ValueError("intent_seal")


def hashes():
    check(fingerprint(ROOT/"criteria.sha256") == SEAL["criteria"])
    check(fingerprint(Path("scripts/freeze_intent.py")) == SEAL["generator"])
    for line in (ROOT/"criteria.sha256").read_text().splitlines():
        expected, key = line.split()
        check(fingerprint(ROOT/key) == expected)
    return {str(p):fingerprint(p) for p in SOURCES}


def bundle():
    check(hashes() == json.loads((ROOT/"runtime.json").read_text()))
    check(fingerprint(ROOT/"stimuli.json") == SEAL["input"])
    data = json.loads((ROOT/"stimuli.json").read_text())
    check(len(data["cases"]) == 84 and sorted(data["order"]) == sorted(
        [i,arm,k] for i in range(84) for arm in GATE["arms"] for k in range(3)))
    return data


def predict():
    data = bundle()
    payload = "".join(json.dumps(dict(data=data["cases"][i],arm=a))+"\n" for i,a,_ in data["order"])
    result = subprocess.run([sys.executable,"-B","-m","scripts.intent_runner"],
                            input=payload, text=True, env={"PYTHONUTF8":"1"},
                            capture_output=True, timeout=120, check=True)
    predictions = [json.loads(line) for line in result.stdout.splitlines()]
    check(len(predictions) == 756)
    put(ROOT/"outputs.json", predictions)
    put(ROOT/"committed.json", {name:fingerprint(ROOT/name) for name in ("outputs.json","runtime.json")})


def mutations(answer):
    if answer["status"] == "clarify":
        yield {**answer,"measure":{}}
        return
    for key in ("value","period","unit","citation","cause"):
        x = deepcopy(answer)
        if key == "value":
            x["measure"]["after"] = "-1"
        elif key == "period":
            x["periods"].reverse()
        elif key == "unit":
            x["measure"]["unit"] = "USD"
        elif key == "citation":
            x["measure"]["citations"][0] = "0"*64
        else:
            x["cause"] = "unsupported"
        yield x


def grade(path):
    data = bundle()
    check(json.loads((ROOT/"committed.json").read_text()) ==
          {k:fingerprint(ROOT/k) for k in ("outputs.json","runtime.json")})
    check(fingerprint(path) == SEAL["private"])
    keys = json.loads(path.read_text())
    check(Counter(k["kind"] for k in keys) == {s:6 for s in GATE["scenarios"]})
    results = json.loads((ROOT/"outputs.json").read_text())
    oracle = runpy.run_path(str(ROOT/"oracle.py"))
    review = oracle["review"]
    records, open_pairs = [], {}
    for (i,arm,k), row in zip(data["order"],results,strict=True):
        case, private = data["cases"][i], keys[i]
        answer = row.get("answer", {})
        reads = row.get("reads", [])
        rec = dict(i=i, arm=arm, repeat=k, passed=False, attempted=0, rejected=0,
                   digest=oracle["sha"]([answer,reads]), reads=len(reads),
                   us=row.get("us"), status=answer.get("status","error"))
        try:
            action = review(case, private, row)
            for changed in mutations(answer):
                rec["attempted"] += 1
                try:
                    review(case, private, dict(answer=changed,reads=reads))
                except ValueError:
                    rec["rejected"] += 1
            rec["passed"] = rec["attempted"] == rec["rejected"]
            if rec["passed"] and arm != "literal" and private["kind"] == "open_decline":
                open_pairs.setdefault((i,k),set()).add(action)
        except ValueError as error:
            rec["failure"] = str(error)
        except Exception as error:
            rec["failure"] = type(error).__name__
        records.append(rec)
    report = {}
    for arm in GATE["arms"]:
        group = [r for r in records if r["arm"]==arm]
        stable = sum(len({r["digest"] for r in group if r["i"]==i})==1 for i in range(84))
        passed = sum(r["passed"] for r in group)
        report[arm] = dict(passed=passed, attempts=len(group), stable=stable,
            accepted=stable==84 and passed==252, reads=sum(r["reads"] for r in group),
            median_us=median([r["us"] for r in group if r["us"] is not None] or [None]),
            rejected=sum(r["rejected"] for r in group), mutations=sum(r["attempted"] for r in group),
            failures=Counter(r.get("failure","mutation") for r in group if not r["passed"]),
            outcomes=Counter(r["status"] for r in group))
    report["distinct_open"] = sum(x=={"composition","segment"} for x in open_pairs.values())
    put(ROOT/"results.json",dict(summary=report,records=records))
    print(json.dumps(report))


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        put(ROOT/"runtime.json",hashes())
    elif sys.argv[1] == "predict":
        predict()
    elif sys.argv[1] == "grade":
        grade(Path(sys.argv[2]))
