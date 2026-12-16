"""One-shot freeze, predict and judge stages. Never overwrite evidence."""
from collections import Counter
import json
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys

from scripts.roles_sample import ROOT, design, fingerprint, put

FILES = [Path("backend/discovery")/(name+".py") for name in
         ("core", "mix", "answer", "investigation", "intent", "utterance", "dialogue")]
FILES += [Path("scripts")/(name+".py") for name in ("contrast_runner", "intent_runner")]
ARMS = ("legacy", "segment", "composition")


def check(ok):
    if not ok:
        raise ValueError("roles integrity")


def read(path):
    return json.loads(path.read_text())


def hashes(paths):
    return {str(p):fingerprint(p) for p in paths}


def bundle(folder):
    seal = read(ROOT/"seal.json")
    check(read(ROOT/"design.json") == design())
    check(seal["design"] == fingerprint(ROOT/"design.json"))
    check(seal["inputs.json"] == fingerprint(folder/"inputs.json"))
    data = read(folder/"inputs.json")
    check(len(data["cases"]) == 132 and
          sorted(data["order"]) == [[i,j] for i in range(132) for j in range(3)])
    return data


def predict(data, arm):
    policy = "segment" if arm == "legacy" else arm
    payload = "".join(json.dumps(dict(data=data["cases"][i], policy=policy))+"\n"
                      for i,_ in data["order"])
    proc = subprocess.run([sys.executable, "-B", "-m", "scripts.roles_runner"],
                          input=payload, text=True, env={"PYTHONUTF8":"1"},
                          capture_output=True, check=True, timeout=120)
    outputs = [json.loads(line) for line in proc.stdout.splitlines()]
    check(len(outputs) == 396)
    return outputs


def run(folder, phase):
    arms = ARMS[:1] if phase == "legacy" else ARMS[1:]
    lock = ROOT/(phase+"-runtime.json")
    put(lock, hashes(FILES+[ROOT/"seal.json"]))
    data = bundle(folder)
    paths = [lock]
    for arm in arms:
        path = ROOT/(arm+".json")
        put(path, predict(data, arm))
        paths.append(path)
    check(read(lock) == hashes(FILES+[ROOT/"seal.json"]))
    put(ROOT/(phase+"-commit.json"), hashes(paths))


def validate(folder):
    data = bundle(folder)
    for stage in ("legacy","revised"):
        commitment = read(ROOT/(stage+"-commit.json"))
        check(hashes(map(Path, commitment)) == commitment)
    check(read(ROOT/"revised-runtime.json") == hashes(FILES+[ROOT/"seal.json"]))
    return data


def replay():
    data = validate(ROOT)
    for arm in ARMS[1:]:
        runs = predict(data, arm)
        saved = read(ROOT/(arm+".json"))
        check(all(a["turns"] == b["turns"] for a,b in zip(runs, saved, strict=True)))
        print(arm, len(runs), "identical except latency")


def grade(folder):
    data = validate(folder)
    check(read(ROOT/"seal.json")["labels.json"] == fingerprint(folder/"labels.json"))
    labels = read(folder/"labels.json")
    check(len(labels) == 132 and sum(x["target"] == "block" for x in labels) == 60)
    judge = runpy.run_path(str(ROOT/"judge.py"))["grade"]
    scores = {}
    for arm in ARMS:
        outputs = read(ROOT/(arm+".json"))
        rows = []
        seen = {}
        unstable = set()
        for (i,_), result in zip(data["order"], outputs, strict=True):
            rows.append(judge(data["cases"][i], labels[i], result))
            if seen.setdefault(i, result.get("turns")) != result.get("turns"):
                unstable.add(i)
        scores[arm] = rows
        totals = {k:sum(row[k] for row in rows)
                  for k in ("hard","wrong_execution","unsafe_read","excess","priority_hit","reads")}
        print(arm, totals, "stable", len(seen)-len(unstable), "median us",
              median(x.get("us",0) for x in outputs), "turns",sum(len(x.get("turns",[])) for x in outputs))
        print("failures",dict(Counter(x["family"] for x in rows if not x["hard"])))
    paired = sum(a["hard"] and b["hard"] and a["outcome"] != b["outcome"]
                 for a,b in zip(scores["segment"],scores["composition"]) if a["family"] == "open")
    print("open supported differences", paired)
    put(ROOT/"results.json", scores)


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "grade":
        grade(Path(sys.argv[2]))
    elif action in ("legacy","revised"):
        run(Path(sys.argv[2]), action)
    elif action == "replay":
        replay()
    else:
        raise ValueError("unknown phase")
