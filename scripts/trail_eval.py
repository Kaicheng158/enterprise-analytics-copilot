"""Freeze, score and replay the same multi-turn conversations."""
from collections import Counter
import json
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys

from scripts.trail_sample import DESIGN, ROOT, fingerprint, hashes, put

BASE = [Path("backend/discovery")/(k+".py") for k in
        ("core","mix","intent","investigation","answer","utterance","dialogue","comparison")]
BASE.append(ROOT/"seal.json")
CURRENT = BASE + [Path("backend/discovery")/(k+".py") for k in ("dialogue_v3","business")]


def read(path):
    return json.loads(path.read_text())


def check(ok):
    if not ok:
        raise ValueError("trail integrity")


def bundle(folder):
    seal = read(ROOT/"seal.json")
    check(read(ROOT/"design.json")==hashes(DESIGN))
    check(fingerprint(ROOT/"design.json")==seal["design"])
    check(fingerprint(folder/"inputs.json")==seal["inputs.json"])
    data = read(folder/"inputs.json")
    check(len(data["cases"])==120 and sorted(data["order"])==
          [[i,k] for i in range(120) for k in range(3)])
    check(sum(len(c["turns"]) for c in data["cases"])==180)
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
    files = BASE if stage=="old" else CURRENT
    lock = ROOT/(stage+"-runtime.json")
    put(lock,hashes(files))
    data = bundle(folder)
    paths = [lock]
    for arm in (["old"] if stage=="old" else ["segment","composition"]):
        path = ROOT/(arm+".json")
        put(path,predict(data,"segment" if arm=="old" else arm))
        paths.append(path)
    check(read(lock)==hashes(files))
    put(ROOT/(stage+"-commit.json"),hashes(paths))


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
        print(arm,len(saved),"identical except timing")


def grade(folder):
    data = validate(folder)
    check(fingerprint(folder/"labels.json")==read(ROOT/"seal.json")["labels.json"])
    labels = read(folder/"labels.json")
    check(Counter(x["kind"] for l in labels for x in l["keys"])==
          dict(measure=126,why=18,false=6,empty=6,prompt=6,block=18))
    judge = runpy.run_path(str(ROOT/"judge.py"))["grade"]
    scores = {}
    for arm in ("old","segment","composition"):
        records = read(ROOT/(arm+".json"))
        seen,unstable,rows = {},set(),[]
        for (i,_),result in zip(data["order"],records,strict=True):
            if seen.setdefault(i,result.get("turns"))!=result.get("turns"):
                unstable.add(i)
            rows.append(judge(data["cases"][i],labels[i],result))
        scores[arm]=rows
        flat = sum(rows,[])
        print(arm,sum(all(x["ok"] for x in row) for row in rows), "stable",len(seen)-len(unstable),
              "us",median(x.get("us",0) for x in records),Counter(r["kind"] for r in flat if r["ok"]))
        print({k:sum(x[k] for x in flat) for k in ("reads","unsafe","excess")},
              Counter(x["error"] for x in flat if not x["ok"]))
    put(ROOT/"results.json",scores)


if __name__ == "__main__":
    phase = sys.argv[1]
    if phase in ("old","new"):
        run(Path(sys.argv[2]),phase)
    elif phase=="grade":
        grade(Path(sys.argv[2]))
    elif phase=="replay":
        replay()
    else:
        raise ValueError(phase)
