"""Replay sealed v5 dialogues without importing private labels."""
from pathlib import Path
import json
import subprocess
import sys

from scripts.reference_sample import DESIGN, ROOT, hashes, fingerprint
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
    original["scripts/trail_eval.py"] = fingerprint(ROOT/"archive/trail_eval.py")
    original["scripts/reference_eval.py"] = fingerprint(ROOT/"preflight/reference_eval.py")
    check(read(ROOT/"design.json")==original)
    check(fingerprint(ROOT/"design.json")==seal["design"])
    path = folder/(part+".json")
    check(fingerprint(path)==seal[part])
    data = read(path)
    check(len(data["cases"])==STAGES[part] and sorted(data["order"])==
          [[i,k] for i in range(STAGES[part]) for k in range(3)])
    return data


def verify_active(part="reference"):
    # Keep the sealed driver and the current replay adapter independently pinned.
    paths = read(ROOT/"replay.json")
    check(paths==hashes(map(Path,paths)))
    manifest = hashes(sources(part))
    manifest["scripts/reference_eval.py"] = fingerprint(ROOT/"archive/reference_eval.py")
    check(read(ROOT/part/"runtime.json")==manifest)


def validate(folder,part):
    data = load(folder,part)
    for stage in ("old",part):
        commitments = read(ROOT/stage/"commit.json")
        check(commitments==hashes(map(Path,commitments)))
    verify_active(part)
    return data


def replay(part):
    data = validate(ROOT,part)
    for arm in ARMS:
        saved = read(ROOT/part/(part+"-"+arm+".json"))
        check(all(x["turns"]==y["turns"] for x,y in zip(predict(data,arm),saved,strict=True)))
        print(part,arm,len(saved),"identical except timing")


if __name__ == "__main__":
    if len(sys.argv)!=3 or sys.argv[1]!="replay" or sys.argv[2] not in STAGES:
        raise ValueError("sealed evaluation; use replay with reference or contribution")
    replay(sys.argv[2])
