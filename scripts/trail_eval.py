"""Preserve the sealed v4 run and separately check a repaired runtime."""
import json
from pathlib import Path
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
    original = hashes(DESIGN)
    original["scripts/trail_eval.py"] = fingerprint(ROOT/"archive/trail_eval.py")
    check(read(ROOT/"design.json")==original)
    check(fingerprint(ROOT/"design.json")==seal["design"])
    check(fingerprint(folder/"inputs.json")==seal["inputs.json"])
    data = read(folder/"inputs.json")
    check(len(data["cases"])==120 and sorted(data["order"])==
          [[i,k] for i in range(120) for k in range(3)])
    check(sum(len(c["turns"]) for c in data["cases"])==180)
    return data


def predict(data, policy, *, archived=False):
    payload = "".join(json.dumps(dict(data=data["cases"][i],policy=policy))+"\n"
                      for i,_ in data["order"])
    module = "scripts.trail_archive" if archived else "scripts.roles_runner"
    proc = subprocess.run([sys.executable,"-B","-m",module], input=payload,
                          text=True, env={"PYTHONUTF8":"1"}, capture_output=True, timeout=120, check=True)
    records = list(map(json.loads,proc.stdout.splitlines()))
    check(len(records)==360)
    return records


def validate(folder):
    data = bundle(folder)
    for stage in ("old","new"):
        commit = read(ROOT/(stage+"-commit.json"))
        check(commit==hashes(map(Path,commit)))
    original = hashes(CURRENT)
    original["backend/discovery/dialogue.py"] = fingerprint(ROOT/"archive/dialogue.py")
    check(read(ROOT/"new-runtime.json")==original)
    return data


def replay():
    data = validate(ROOT)
    for arm in ("segment","composition"):
        saved = read(ROOT/(arm+".json"))
        check(all(r["turns"]==s["turns"] for r,s in zip(predict(data,arm,archived=True),saved,strict=True)))
        print("archived",arm,len(saved),"identical except timing")
    path = ROOT/"repair"
    from scripts.trail_next import verify_repair
    verify_repair(path/"runtime.json")
    repaired = read(path/"predictions.json")
    for arm, saved in repaired.items():
        check(all(r["turns"]==s["turns"] for r,s in zip(predict(data,arm),saved,strict=True)))
        print("current",arm,len(saved),"identical except timing")


if __name__ == "__main__":
    if sys.argv[1:] != ["replay"]:
        raise ValueError("sealed evaluation; use replay")
    replay()
