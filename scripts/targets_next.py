"""Separate original-denominator repair from the fresh synthetic transfer set."""
from pathlib import Path
import sys

from scripts.targets_eval import (ARMS,ROOT,check,fingerprint,hashes,inputs,load,predict,
                                  put,read,score)

EXTRA = ROOT/"transfer"
REPAIR = ROOT/"repair"
SETS = ((REPAIR,96),(EXTRA,32))


def runtime():
    _,files = inputs()
    files.update(hashes([Path("scripts/targets_next.py"),Path("scripts/targets_archive.py"),
                         EXTRA/"gate.json",ROOT/"results-seal.json"]))
    return files


def data_for(path,n):
    check(runtime()==read(REPAIR/"runtime.json"))
    if path==REPAIR:
        return load()
    check((path,n)==(EXTRA,32))
    gate = read(EXTRA/"gate.json")
    check(hashes(gate["files"])==gate["files"])
    check(fingerprint(path/"input.json")==gate["inputs"])
    data = read(path/"input.json")
    check(len(data["cases"])==n and sorted(data["order"])==
          [[i,r] for i in range(n) for r in range(3)])
    return data


def prediction_files():
    return [path/"outputs.json" for path,_ in SETS]+[REPAIR/"runtime.json"]


def result_files():
    return [path/"results.json" for path,_ in SETS]+[REPAIR/"predictions.json"]


def sealed():
    check(hashes(prediction_files())==read(REPAIR/"predictions.json"))
    for path,n in SETS:
        yield path,n,data_for(path,n),read(path/"outputs.json")


def seal(extra):
    REPAIR.mkdir()
    put(REPAIR/"runtime.json",runtime())
    source = Path(extra)/"input.json"
    check(fingerprint(source)==read(EXTRA/"gate.json")["inputs"])
    put(EXTRA/"input.json",read(source))
    for path,n in SETS:
        put(path/"outputs.json",predict(data_for(path,n)))
    put(REPAIR/"predictions.json",hashes(prediction_files()))


def grade(original,extra):
    passed = True
    for path,n,data,pred in sealed():
        gate = read((EXTRA if path==EXTRA else ROOT)/"gate.json")
        key = Path(extra if path==EXTRA else original)/"key.json"
        check(fingerprint(key)==gate["key"])
        print(path.name)
        results = score(data,pred,read(key))
        put(path/"results.json",results)
        stats = results["candidate"]["stats"]
        passed &= (stats["hard"],stats["stable"],stats["wrong"],stats["over"])==(3*n,n,0,0)
    put(REPAIR/"results-seal.json",hashes(result_files()))
    if not passed:
        raise SystemExit("HOLD")


def replay():
    check(hashes(result_files())==read(REPAIR/"results-seal.json"))
    for path,n,data,pred in sealed():
        for arm,out in predict(data).items():
            old = pred[arm]
            same = sum(a==b and out["pool"][a]==old["pool"][b]
                       for (a,_),(b,_) in zip(out["order"],old["order"],strict=True))
            print(path.name,arm,same,"/",3*n)
            check(same==3*n)


if __name__=="__main__":
    {"seal":seal,"grade":grade,"replay":replay}[sys.argv[1]](*sys.argv[2:])
