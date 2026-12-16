"""Fresh directional conversations with fixed labels independent of future turns."""
from pathlib import Path
import sys

from scripts.trail_sample import ROOT as PARENT, DESIGN, hashes, fingerprint
from scripts.trail_eval import check, predict, read, CURRENT

ROOT = Path("eval/datasets/trail-v4b")


def design():
    prior = read(PARENT/"design.json")
    current = hashes(DESIGN)
    archive = PARENT/"archive/trail_eval.py"
    if archive.exists():
        current["scripts/trail_eval.py"] = fingerprint(archive)
    check(prior==current)
    current["scripts/trail_next.py"] = fingerprint(ROOT/"archive/trail_next.py")
    return current | hashes([ROOT/"gate.json"])


def load(folder):
    seal = read(ROOT/"seal.json")
    check(read(ROOT/"design.json")==design() and fingerprint(ROOT/"design.json")==seal["design"])
    check(fingerprint(folder/"inputs.json")==seal["inputs.json"])
    data = read(folder/"inputs.json")
    check(len(data["cases"])==120 and sorted(data["order"])==
          [[i,r] for i in range(120) for r in range(3)])
    return data


def verify_repair(path):
    from scripts.reference_eval import verify_active
    manifest = hashes(CURRENT)
    manifest["backend/discovery/dialogue.py"] = fingerprint(ROOT/"archive/dialogue.py")
    check(read(path)==manifest)
    verify_active()


def validate(folder):
    data = load(folder)
    for stage in ("control","new"):
        lock = read(ROOT/(stage+"-commit.json"))
        check(lock==hashes(map(Path,lock)))
    verify_repair(ROOT/"new-runtime.json")
    return data


def replay():
    data = validate(ROOT)
    for arm in ("segment","composition"):
        saved = read(ROOT/(arm+".json"))
        check(all(r["turns"]==s["turns"] for r,s in zip(predict(data,arm),saved,strict=True)))
        print(arm,len(saved),"identical except timing")


if __name__ == "__main__":
    if sys.argv[1:] != ["replay"]:
        raise ValueError("sealed evaluation; use replay")
    replay()
