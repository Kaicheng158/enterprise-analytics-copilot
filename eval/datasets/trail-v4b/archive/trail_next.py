"""Fresh directional conversations with fixed labels independent of future turns."""
from collections import Counter
from pathlib import Path
import runpy
from statistics import median
import sys
from tempfile import mkdtemp

from scripts.trail_sample import ROOT as PARENT, DESIGN, dialogues, hashes, rng, put, fingerprint
from scripts.trail_eval import check, predict, read, CURRENT

ROOT = Path("eval/datasets/trail-v4b")


def design():
    prior = read(PARENT/"design.json")
    current = hashes(DESIGN)
    archive = PARENT/"archive/trail_eval.py"
    if archive.exists():
        current["scripts/trail_eval.py"] = fingerprint(archive)
    check(prior==current)
    return current | hashes([ROOT/"gate.json",Path("scripts/trail_next.py")])


def draw():
    put(ROOT/"design.json",design())
    vocabulary = ["交接 核准批次 生产批次","送达 派送包裹 出库包裹","转正 试岗员工 入职员工",
                  "结项 在研项目 立项项目","出勤 排班人员 在册人员","兑换 领码用户 注册用户"]
    items = []
    for words in vocabulary:
        for case,label in dialogues(words):
            first = label["keys"][0]
            if first["kind"]=="measure" and case["turns"][0][1].endswith(("次数","总数","总量","比例")):
                case["turns"][0][1] += rng.choice(["是涨了还是跌了","上升还是下降"])
            for key in label["keys"]:
                if key["kind"]=="measure":
                    key["plain"] = False
            items.append((case,label))
    rng.shuffle(items)
    order = [[i,k] for i in range(len(items)) for k in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-trail-next-"))
    put(folder/"inputs.json",dict(cases=[x for x,_ in items],order=order))
    put(folder/"labels.json",[y for _,y in items])
    put(ROOT/"seal.json",{k:fingerprint(folder/k) for k in ("labels.json","inputs.json")}
        | {"design":fingerprint(ROOT/"design.json")})
    print(folder)


def load(folder):
    seal = read(ROOT/"seal.json")
    check(read(ROOT/"design.json")==design() and fingerprint(ROOT/"design.json")==seal["design"])
    check(fingerprint(folder/"inputs.json")==seal["inputs.json"])
    data = read(folder/"inputs.json")
    check(len(data["cases"])==120 and sorted(data["order"])==
          [[i,r] for i in range(120) for r in range(3)])
    return data


def run(folder,stage):
    data = load(folder)
    lock = ROOT/(stage+"-runtime.json")
    put(lock,hashes(CURRENT))
    files = [lock]
    for arm in (["control"] if stage=="control" else ["segment","composition"]):
        target = ROOT/(arm+".json")
        put(target,predict(data,"composition" if arm=="control" else arm))
        files.append(target)
    check(read(lock)==hashes(CURRENT))
    put(ROOT/(stage+"-commit.json"),hashes(files))


def validate(folder):
    data = load(folder)
    for stage in ("control","new"):
        lock = read(ROOT/(stage+"-commit.json"))
        check(lock==hashes(map(Path,lock)))
    check(read(ROOT/"new-runtime.json")==hashes(CURRENT))
    return data


def grade(folder):
    data = validate(folder)
    check(fingerprint(folder/"labels.json")==read(ROOT/"seal.json")["labels.json"])
    labels = read(folder/"labels.json")
    check(Counter(x["kind"] for l in labels for x in l["keys"])==
          dict(measure=126,why=18,false=6,empty=6,prompt=6,block=18))
    judge = runpy.run_path(str(PARENT/"judge.py"))["grade"]
    scores = {}
    for arm in ("control","segment","composition"):
        out = read(ROOT/(arm+".json"))
        rows,seen,unstable = [],{},set()
        for (i,_),r in zip(data["order"],out,strict=True):
            rows.append(judge(data["cases"][i],labels[i],r))
            if seen.setdefault(i,r.get("turns"))!=r.get("turns"):
                unstable.add(i)
        scores[arm] = rows
        flat = sum(rows,[])
        print(arm,sum(all(t["ok"] for t in turn) for turn in rows),
              "stable",len(seen)-len(unstable),"us",median(r.get("us",0) for r in out),
              {k:sum(t[k] for t in flat) for k in ("reads","unsafe","excess")},
              Counter(t["error"] for t in flat if not t["ok"]))
    put(ROOT/"results.json",scores)


def replay():
    data = validate(ROOT)
    for arm in ("segment","composition"):
        saved = read(ROOT/(arm+".json"))
        check(all(r["turns"]==s["turns"] for r,s in zip(predict(data,arm),saved,strict=True)))
        print(arm,len(saved),"identical except timing")


if __name__ == "__main__":
    action = sys.argv[1]
    if action=="draw":
        draw()
    elif action in ("control","new"):
        run(Path(sys.argv[2]),action)
    elif action=="grade":
        grade(Path(sys.argv[2]))
    elif action=="replay":
        replay()
    else:
        raise ValueError(action)
