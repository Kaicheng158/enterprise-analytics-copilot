"""Staged, exclusive v5 predictions. Grade with the private partition only after sealing."""
from collections import Counter
from pathlib import Path
import runpy
import json
import subprocess
from statistics import median
import sys

from scripts.reference_sample import DESIGN, ROOT, hashes, put, fingerprint
from scripts.trail_eval import CURRENT, check, read

STAGES = {"reference":72,"contribution":24}
ARMS = ("segment","composition")


def predict(data,policy):
    payload = "".join(json.dumps(dict(data=data["cases"][i],policy=policy))+"\n"
                      for i,_ in data["order"])
    proc = subprocess.run([sys.executable,"-B","-m","scripts.roles_runner"], input=payload,
                          text=True,env={"PYTHONUTF8":"1"},capture_output=True,timeout=120,check=True)
    records = list(map(json.loads,proc.stdout.splitlines()))
    check(len(records)==len(data["order"]))
    return records


def sources(stage):
    paths = CURRENT + [ROOT/"seal.json",Path("scripts/reference_eval.py")]
    if stage!="old":
        paths.append(Path("backend/discovery/reference.py"))
    if stage!="old":
        paths.append(Path("backend/discovery/contribution.py"))
    return paths


def load(folder,part):
    seal = read(ROOT/"seal.json")
    original = hashes(DESIGN)
    original["scripts/reference_eval.py"] = fingerprint(ROOT/"preflight/reference_eval.py")
    check(read(ROOT/"design.json")==original)
    check(fingerprint(ROOT/"design.json")==seal["design"])
    path = folder/(part+".json")
    check(fingerprint(path)==seal[part])
    data = read(path)
    check(len(data["cases"])==STAGES[part] and sorted(data["order"])==
          [[i,k] for i in range(STAGES[part]) for k in range(3)])
    return data


def run(folder,stage):
    directory = ROOT/stage
    directory.mkdir(exist_ok=False)
    lock = directory/"runtime.json"
    put(lock,hashes(sources(stage)))
    paths = [lock]
    for part in (STAGES if stage=="old" else [stage]):
        data = load(folder,part)
        for arm in (["segment"] if stage=="old" else ARMS):
            path = directory/(part+"-"+arm+".json")
            put(path,predict(data,arm))
            paths.append(path)
    check(read(lock)==hashes(sources(stage)))
    put(directory/"commit.json",hashes(paths))


def validate(folder,part):
    data = load(folder,part)
    for stage in ("old",part):
        commitments = read(ROOT/stage/"commit.json")
        check(commitments==hashes(map(Path,commitments)))
    check(read(ROOT/part/"runtime.json")==hashes(sources(part)))
    return data


def grade(folder,part):
    data = validate(folder,part)
    path = folder/(part+"-private.json")
    check(fingerprint(path)==read(ROOT/"seal.json")[part+"-private"])
    labels = read(path)
    check(len(labels)==STAGES[part])
    judge = runpy.run_path(str(ROOT/"judge.py"))["grade"]
    scores = {}
    for arm in ("old",*ARMS):
        records = read(ROOT/("old" if arm=="old" else part)/(part+"-"+("segment" if arm=="old" else arm)+".json"))
        rows,seen,unstable = [],{},set()
        for (i,_),result in zip(data["order"],records,strict=True):
            rows.append(judge(data["cases"][i],labels[i],result))
            if seen.setdefault(i,result.get("turns")) != result.get("turns"):
                unstable.add(i)
        scores[arm]=rows
        flat = sum(rows,[])
        print(arm,"pass",sum(all(t["error"] is None for t in r) for r in rows),
              "stable",len(seen)-len(unstable),"turns",len(flat),"us",median(r.get("us",0) for r in records),
              {k:sum(t[k] for t in flat) for k in ("reads","excess")},
              Counter(t["error"] for t in flat if t["error"] is not None))
    put(ROOT/part/"results.json",scores)


def replay(part):
    data = validate(ROOT,part)
    for arm in ARMS:
        saved = read(ROOT/part/(part+"-"+arm+".json"))
        check(all(x["turns"]==y["turns"] for x,y in zip(predict(data,arm),saved,strict=True)))
        print(part,arm,len(saved),"identical except timing")


if __name__ == "__main__":
    command,part = sys.argv[1:3]
    check(part in STAGES or part=="old" and command=="run")
    if command=="run":
        run(Path(sys.argv[3]),part)
    elif command=="grade":
        grade(Path(sys.argv[3]),part)
    elif command=="replay":
        replay(part)
    else:
        raise ValueError(command)
