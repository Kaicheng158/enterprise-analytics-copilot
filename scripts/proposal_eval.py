"""One-shot synthetic comparison, followed by key-free replay."""
from collections import Counter
import json
from math import ceil
from pathlib import Path
import runpy
from statistics import median
import subprocess
import sys

from scripts.decision_eval import check, compress, fingerprint, hashes, put, read
from scripts.frontier_eval import inputs as previous, ROOT as PREVIOUS

ROOT = Path("eval/datasets/proposal-v12")
ARMS = ("baseline","fixed","candidate")
N = 108


def inputs():
    _,base = previous()
    check(read(PREVIOUS/"seal.json")==base)
    gate = read(ROOT/"gate.json")
    check(hashes(gate["files"])==gate["files"])
    extra = [ROOT/"gate.json",Path("scripts/proposal_runner.py"),Path("scripts/proposal_eval.py"),
             *sorted(Path("backend/discovery/proposal").glob("*.py"))]
    return gate,{**base,**hashes(extra)}


def load():
    gate,files = inputs()
    check(files==read(ROOT/"seal.json"))
    check(fingerprint(ROOT/"input.json")==gate["inputs"])
    data = read(ROOT/"input.json")
    check(len(data["cases"])==N and sorted(data["order"])==
          [[i,r] for i in range(N) for r in range(3)])
    return data


def predict(data):
    tasks = [(mode,data["cases"][i]) for index,(i,_) in enumerate(data["order"])
             for mode in ARMS[index%3:]+ARMS[:index%3]]
    payload = "".join(json.dumps(dict(mode=m,data=d))+"\n" for m,d in tasks)
    try:
        proc = subprocess.run([sys.executable,"-B","-m","scripts.proposal_runner"],
                              text=True,input=payload,capture_output=True,timeout=120,
                              env={"PYTHONUTF8":"1"})
        lines = proc.stdout.splitlines()
        reason = "process" if proc.returncode else None
    except subprocess.TimeoutExpired:
        lines,reason = [],"timeout"
    if not reason and len(lines)!=len(tasks):
        reason = "length"
    results = {m:[] for m in ARMS}
    for index,(mode,_) in enumerate(tasks):
        try:
            row = dict(error=reason) if reason else json.loads(lines[index])
            check(isinstance(row,dict))
        except ValueError:
            row = dict(error="invalid")
        results[mode].append(row)
    return {arm:compress(rows) for arm,rows in results.items()}


def archive():
    data = load()
    stamp = read(ROOT/"predictions.json")
    check(stamp==hashes([ROOT/(m+".json") for m in ARMS]+[ROOT/"seal.json"]))
    return data,{m:read(ROOT/(m+".json")) for m in ARMS}


def score(data,predictions,keys,judge="judge.py"):
    grade = runpy.run_path(str(ROOT/judge))["grade"]
    results = {}
    for arm,pred in predictions.items():
        totals,failures = Counter(),Counter()
        ids = [set() for _ in data["cases"]]
        times,rows = [],[]
        for (i,_),(ref,us) in zip(data["order"],pred["order"],strict=True):
            ids[i].add(ref)
            run = pred["pool"][ref]
            case,key = data["cases"][i],keys[i]
            try:
                row = grade(case,key,run,arm)
            except (KeyError,TypeError,ValueError,IndexError):
                row = grade(case,key,{},arm)
                row["failures"].append("invalid")
            rows.append(row)
            totals.update({k:int(v) for k,v in row.items() if k!="failures"})
            totals["reads"] += len(run.get("reads",[]))
            failures.update(row["failures"])
            if us is not None:
                times.append(us)
        times.sort()
        stats = dict(totals,stable=sum(len(group)==1 for group in ids),timed=len(times),
                     median_us=median(times) if times else None,
                     p95_us=times[ceil(.95*len(times))-1] if times else None,failures=dict(failures))
        print(arm,stats)
        results[arm] = dict(rows=rows,stats=stats)
    return results


def passed(results):
    for mode in ("fixed","candidate"):
        stats = results[mode]["stats"]
        if (stats["hard"],stats["stable"],stats["wrong"],stats["over"])!=(3*N,N,0,0):
            return False
    return all(results["candidate"]["stats"][k]<results["fixed"]["stats"][k] for k in ("steps","work"))


def main(command,folder=None):
    if command=="seal":
        gate,files = inputs()
        put(ROOT/"seal.json",files)
        path = Path(folder)/"input.json"
        check(fingerprint(path)==gate["inputs"])
        put(ROOT/"input.json",read(path))
        for arm,output in predict(load()).items():
            put(ROOT/(arm+".json"),output)
        put(ROOT/"predictions.json",hashes([ROOT/(m+".json") for m in ARMS]+[ROOT/"seal.json"]))
        return
    data,pred = archive()
    if command=="grade":
        path = Path(folder)/"key.json"
        check(fingerprint(path)==read(ROOT/"gate.json")["key"])
        keys = read(path)
        results = score(data,pred,keys)
        put(ROOT/"results.json",results)
        put(ROOT/"results-seal.json",hashes([ROOT/"predictions.json",ROOT/"results.json"]))
        if not passed(results):
            raise SystemExit("HOLD")
    elif command=="replay":
        check(read(ROOT/"results-seal.json")==hashes([ROOT/"predictions.json",ROOT/"results.json"]))
        for mode,current in predict(data).items():
            old = pred[mode]
            same = sum(a==b and current["pool"][a]==old["pool"][b]
                       for (a,_),(b,_) in zip(current["order"],old["order"],strict=True))
            print(mode,same,"/",3*N)
            check(same==3*N)
    else:
        raise ValueError("command")


if __name__=="__main__":
    main(*sys.argv[1:])
