"""Exclusive baseline and candidate runs, followed by detached assessment."""
from collections import Counter
import json
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys

from scripts.time_sample import ROOT, DESIGN, hashes, fingerprint, put

BASE = [Path("backend/discovery")/(k+".py") for k in
        ("core","mix","intent","investigation","answer","utterance","dialogue")]
BASE.append(ROOT/"seal.json")
CURRENT = BASE + [Path("backend/discovery/comparison.py")]


def read(p):
    return json.loads(p.read_text())


def check(ok):
    if not ok:
        raise ValueError("time integrity")


def bundle(folder):
    seal = read(ROOT/"seal.json")
    check(read(ROOT/"design.json") == hashes(DESIGN))
    check(seal["design"] == fingerprint(ROOT/"design.json"))
    check(seal["inputs.json"] == fingerprint(folder/"inputs.json"))
    data = read(folder/"inputs.json")
    check(len(data["cases"])==120 and sorted(data["order"]) ==
          [[i,k] for i in range(120) for k in range(3)])
    return data


def predict(data, policy):
    payload = "".join(json.dumps(dict(data=data["cases"][i],policy=policy))+"\n"
                      for i,_ in data["order"])
    proc = subprocess.run([sys.executable,"-B","-m","scripts.roles_runner"], input=payload,
                          text=True, env={"PYTHONUTF8":"1"}, capture_output=True, timeout=120, check=True)
    records = list(map(json.loads,proc.stdout.splitlines()))
    check(len(records)==360)
    return records


def run(folder, stage):
    sources = BASE if stage=="old" else CURRENT
    lock = ROOT/(stage+"-runtime.json")
    put(lock, hashes(sources))
    data = bundle(folder)
    paths = [lock]
    for arm in (["old"] if stage=="old" else ["segment","composition"]):
        path = ROOT/(arm+".json")
        put(path, predict(data, "segment" if arm=="old" else arm))
        paths.append(path)
    check(read(lock)==hashes(sources))
    put(ROOT/(stage+"-commit.json"), hashes(paths))


def validate(folder):
    data = bundle(folder)
    for stage in ("old","new"):
        commit = read(ROOT/(stage+"-commit.json"))
        check(commit==hashes(map(Path,commit)))
    check(read(ROOT/"new-runtime.json")==hashes(CURRENT))
    return data


def replay():
    data = validate(ROOT)
    for arm in ("segment","composition"):
        saved = read(ROOT/(arm+".json"))
        check(all(r["turns"]==s["turns"] for r,s in zip(predict(data,arm),saved,strict=True)))
        print(arm, len(saved), "identical except timing")


def grade(folder):
    data = validate(folder)
    path = folder/"labels.json"
    check(fingerprint(path)==read(ROOT/"seal.json")["labels.json"])
    labels = read(path)
    check(len(labels)==120 and sum(k["op"]=="block" for k in labels)==36)
    judge = runpy.run_path(str(ROOT/"judge.py"))["grade"]
    scores = {}
    for arm in ("old","segment","composition"):
        first, unstable, pairs, rows = {}, set(), {}, []
        outputs = read(ROOT/(arm+".json"))
        for (i,k), result in zip(data["order"],outputs,strict=True):
            case, label = data["cases"][i], labels[i]
            score = judge(case,label,result)
            rows.append(score)
            if first.setdefault(i,result.get("turns")) != result.get("turns"):
                unstable.add(i)
            if label["kind"] in ("earlier","later") and score["passed"]:
                report = result["turns"][0]["answer"].copy()
                report["lines"] = [x for x in report["lines"] if "comparison" not in x]
                pairs.setdefault((k,str(case["terms"])),[]).append(report)
        paired = sum(len(v)==2 and v[0]==v[1] for v in pairs.values())
        scores[arm] = rows
        totals = {key:sum(r[key] for r in rows) for key in
                  ("facts","directed","passed","first","misexecution","excess","reads")}
        print(arm, totals, "paired",paired,"stable",len(first)-len(unstable),"us",
              median(x.get("us",0) for x in outputs),"turns",sum(len(x.get("turns",[])) for x in outputs))
        print(dict(Counter(r.get("error") for r in rows if not r["passed"])))
    put(ROOT/"results.json",scores)


if __name__ == "__main__":
    action = sys.argv[1]
    if action in ("old","new"):
        run(Path(sys.argv[2]),action)
    elif action=="grade":
        grade(Path(sys.argv[2]))
    elif action=="replay":
        replay()
    else:
        raise ValueError(action)
