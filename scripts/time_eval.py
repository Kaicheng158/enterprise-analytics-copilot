"""Verify historical time-v3 bytes and replay with the currently sealed implementation."""
import json
from pathlib import Path
import subprocess
import sys

from scripts.time_sample import ROOT, DESIGN, hashes, fingerprint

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
    design = hashes(DESIGN)
    design["scripts/time_eval.py"] = fingerprint(ROOT/"archive/time_eval.py")
    check(read(ROOT/"design.json") == design)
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


def verify_versions():
    from scripts.trail_eval import CURRENT as active, ROOT as current_root
    sources = hashes(CURRENT)
    sources["backend/discovery/dialogue.py"] = fingerprint(Path("backend/discovery/dialogue_v3.py"))
    check(read(ROOT/"new-runtime.json")==sources)
    check(read(current_root/"new-runtime.json")==hashes(active))


def validate(folder):
    data = bundle(folder)
    for stage in ("old","new"):
        commit = read(ROOT/(stage+"-commit.json"))
        check(commit==hashes(map(Path,commit)))
    verify_versions()
    return data


def replay():
    data = validate(ROOT)
    for arm in ("segment","composition"):
        saved = read(ROOT/(arm+".json"))
        check(all(r["turns"]==s["turns"] for r,s in zip(predict(data,arm),saved,strict=True)))
        print(arm, len(saved), "identical except timing")


if __name__ == "__main__":
    if sys.argv[1:] != ["replay"]:
        raise ValueError("sealed evaluation; use replay")
    replay()
