"""Seal candidate, predict with inputs only, then grade and replay without overwrites."""
from collections import Counter
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys

from scripts.freeze_intent import fingerprint, put

ROOT = Path("eval/datasets/decision-v6")
ARMS = ("rule","adaptive")
N = 216


def check(ok):
    if not ok:
        raise ValueError("decision archive mismatch")


def read(path):
    return json.loads(path.read_text())


def hashes(paths):
    return {str(p):fingerprint(Path(p)) for p in paths}


def validate():
    gate = read(ROOT/"gate.json")
    check(gate["files"]==hashes(gate["files"]))
    files = sorted(Path("backend/discovery").glob("*.py")) + [
        Path("scripts/"+name+".py") for name in
        ("decision_eval","decision_runner","contrast_runner","intent_runner")]
    files.extend([ROOT/"gate.json", Path("backend/planning/checkpoint_store.py")])
    return gate,hashes(files)


def inputs():
    gate,files = validate()
    check(read(ROOT/"seal.json")==files)
    path = ROOT/"input.json"
    check(fingerprint(path)==gate["inputs"])
    data = read(path)
    check(len(data["cases"])==72 and sorted(data["order"])==
          [[i,r] for i in range(72) for r in range(3)])
    return data


def predict(data):
    jobs = [(mode,data["cases"][i]) for pos,(i,_) in enumerate(data["order"])
            for mode in (ARMS if pos%2 else ARMS[::-1])]
    payload = "".join(json.dumps(dict(mode=m,data=d))+"\n" for m,d in jobs)
    try:
        proc = subprocess.run([sys.executable,"-B","-m","scripts.decision_runner"],
                              text=True,input=payload,capture_output=True,timeout=120,
                              env={"PYTHONUTF8":"1"})
        lines = proc.stdout.splitlines()
        failure = "process" if proc.returncode else "missing"
    except subprocess.TimeoutExpired as exc:
        lines = (exc.stdout or b"").decode(errors="replace").splitlines()
        failure = "timeout"
    result = {m:[] for m in ARMS}
    for pos,(mode,_) in enumerate(jobs):
        try:
            row = json.loads(lines[pos]) if len(lines)<=len(jobs) else dict(error="extra")
            check(isinstance(row,dict))
        except (IndexError,ValueError):
            row = dict(error=failure)
        result[mode].append(row)
    return result


def compress(rows):
    pool,order = {},[]
    for row in rows:
        content = {k:v for k,v in row.items() if k!="us"}
        key = sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()
        pool[key] = content
        order.append([key,row.get("us")])
    return dict(pool=pool,order=order)


def archive():
    data = inputs()
    stamp = read(ROOT/"predictions.json")
    check(hashes(stamp)==stamp)
    return data,{m:read(ROOT/(m+".json")) for m in ARMS}


def score(data,predictions,keys):
    judge = runpy.run_path(str(ROOT/"judge.py"))["grade"]
    all_results = {}
    for arm,pred in predictions.items():
        ids = [set() for _ in range(72)]
        rows,elapsed,reads = [],[],0
        for (index,_),(ref,us) in zip(data["order"],pred["order"],strict=True):
            ids[index].add(ref)
            run = pred["pool"][ref]
            rows.append(judge(data["cases"][index],keys[index],run,arm))
            reads += len(run.get("reads",[]))
            if us is not None:
                elapsed.append(us)
        elapsed.sort()
        stats = {name:sum(row[name] for row in rows) for name in ("hard","focused","covered","panels")}
        stats.update(stable=sum(len(entries)==1 for entries in ids),reads=reads,
                     timed=len(elapsed),median_us=median(elapsed) if elapsed else None,
                     p95_us=elapsed[ceil(.95*len(elapsed))-1] if elapsed else None,
                     failures=dict(Counter(row["failure"] for row in rows if not row["hard"])))
        print(arm,stats)
        all_results[arm] = dict(rows=rows,stats=stats)
    return all_results


def main(command,folder=None):
    if command=="seal":
        gate,files = validate()
        put(ROOT/"seal.json",files)
        source = Path(folder)/"input.json"
        check(fingerprint(source)==gate["inputs"])
        put(ROOT/"input.json",read(source))
        data = inputs()
        predicted = predict(data)
        for arm,rows in predicted.items():
            put(ROOT/(arm+".json"),compress(rows))
        put(ROOT/"predictions.json",hashes([ROOT/(m+".json") for m in ARMS]+[ROOT/"seal.json"]))
        return
    data,predictions = archive()
    if command=="grade":
        path = Path(folder)/"key.json"
        check(fingerprint(path)==read(ROOT/"gate.json")["key"])
        results = score(data,predictions,read(path))
        put(ROOT/"results.json",results)
        put(ROOT/"results-seal.json",hashes([ROOT/"predictions.json",ROOT/"results.json"]))
        if not all(r["stats"]["hard"]==N and r["stats"]["stable"]==72 for r in results.values()):
            raise SystemExit("HOLD")
    elif command=="replay":
        seal = read(ROOT/"results-seal.json")
        check(hashes(seal)==seal)
        for arm,rows in predict(data).items():
            expected = predictions[arm]
            matches = sum({k:v for k,v in row.items() if k!="us"}==expected["pool"][ref]
                          for row,(ref,_) in zip(rows,expected["order"],strict=True))
            print(arm,matches,"/",N)
            check(matches==N)
    else:
        raise ValueError("command")


if __name__=="__main__":
    main(*sys.argv[1:])
