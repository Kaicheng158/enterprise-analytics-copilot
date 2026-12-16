"""Replay the original dialogue denominator against the current implementation.

Two versioned source files changed after the roles-v2 seal. Their original
bytes are preserved under archive and checked against the original hashes.
The old one-shot generation and scoring commands belong to revision 00a76d2.
"""
import json
from pathlib import Path
import subprocess
import sys

from scripts.roles_sample import ROOT, DESIGN, fingerprint, put

ARCHIVE = {
    "backend/discovery/dialogue.py": ROOT/"archive/dialogue.py",
    "scripts/roles_eval.py": ROOT/"archive/roles_eval.py",
}


def check(ok):
    if not ok:
        raise ValueError("roles integrity")


def read(path):
    return json.loads(path.read_text())


def historical(path):
    return fingerprint(ARCHIVE.get(str(path), path))


def validate(folder):
    seal = read(ROOT/"seal.json")
    check(read(ROOT/"design.json") == {str(p): historical(p) for p in DESIGN})
    check(seal["design"] == fingerprint(ROOT/"design.json"))
    check(seal["inputs.json"] == fingerprint(folder/"inputs.json"))
    data = read(folder/"inputs.json")
    check(len(data["cases"]) == 132 and
          sorted(data["order"]) == [[i,j] for i in range(132) for j in range(3)])
    for stage in ("legacy","revised"):
        commitment = read(ROOT/(stage+"-commit.json"))
        check(commitment == {name:fingerprint(Path(name)) for name in commitment})
    manifest = read(ROOT/"revised-runtime.json")
    check(manifest == {name:historical(Path(name)) for name in manifest})
    return data


def replay():
    from scripts.time_eval import CURRENT, ROOT as current_root, hashes

    data = validate(ROOT)
    check(read(current_root/"new-runtime.json") == hashes(CURRENT))
    for arm in ("segment","composition"):
        payload = "".join(json.dumps(dict(data=data["cases"][i],policy=arm))+"\n"
                          for i,_ in data["order"])
        proc = subprocess.run([sys.executable, "-B", "-m", "scripts.roles_runner"],
                              input=payload, text=True, env={"PYTHONUTF8":"1"},
                              capture_output=True, check=True, timeout=120)
        runs = [json.loads(line) for line in proc.stdout.splitlines()]
        saved = read(ROOT/(arm+".json"))
        check(len(runs)==396 and all(a["turns"] == b["turns"]
                                     for a,b in zip(runs,saved,strict=True)))
        print(arm, len(runs), "current dialogue identical except latency")


if __name__ == "__main__":
    if sys.argv[1:] != ["replay"]:
        raise ValueError("sealed evaluation; use replay")
    replay()
