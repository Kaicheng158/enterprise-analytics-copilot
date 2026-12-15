"""Separate design, generation, prediction and grading stages. No overwrite."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import random
import runpy
from statistics import median
import subprocess
import sys
import tempfile

ROOT = Path("eval/datasets/contrast-v1")
GATE = json.loads((ROOT/"gate.json").read_text())
FILES = [ROOT/x for x in ("judge.py", "gate.json", "recovery-gate.json", "criteria.sha256")]
FILES += [Path(x) for x in ("backend/discovery/core.py", "backend/discovery/contrast.py",
                            "scripts/contrast_runner.py", "scripts/evaluate_contrast.py")]


def write(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def require(value):
    if not value:
        raise ValueError("invalid_freeze")


def freeze():
    for line in (ROOT/"criteria.sha256").read_text().splitlines():
        sig, name = line.split()
        require(fingerprint(ROOT/name) == sig)
    write(ROOT/"design.json", {str(x): fingerprint(x) for x in FILES})


def verify():
    require({str(x): fingerprint(x) for x in FILES} == json.loads((ROOT/"design.json").read_text()))


def generate():
    verify()
    private = Path(tempfile.mkdtemp(prefix="contrast-private-", dir="/private/tmp"))
    rng = random.SystemRandom()
    items = []
    for vocabulary in ("入库量 发货量 周转量 退货量", "接线量 回访量 转接量 排队量",
                       "注册量 激活量 留存量 邀请量", "报修量 派单量 完工量 返工量",
                       "播种量 出苗量 移栽量 淘汰量", "检索量 下载量 收藏量 访问量"):
        for task in GATE["cases"]:
            labels = vocabulary.split()
            count = 4 if task == "wide" else 3
            fields = rng.sample(["m_"+chr(i) for i in range(97,123)], count)
            glossary = {k:[v] for k,v in zip(labels, fields)}
            glossary["业务量"] = fields[:2]
            target, focus = None, ""
            if task in ("named", "flat_target"):
                target = fields[0]
                focus = labels[0]
            if task == "ambiguous":
                focus = "业务量"
            if task == "unknown":
                focus = "曝光量"
            signs = [1, -1, rng.choice([-1,1]), 0]
            if task == "parallel":
                signs = [1, 1, rng.choice([0,1])]
            if task == "flat_target":
                signs = [0, -1, 1]
            scale = rng.choice([-1,1])
            periods = [f"t{i}" for i in range(rng.randint(2, 9))]
            rows = []
            for g in range(rng.randint(1, 5)):
                initial = [rng.randint(20,2000) for _ in fields]
                for period in periods:
                    if task == "gap" and period == periods[-2]:
                        continue
                    values = [rng.randint(10,1000) for _ in fields]
                    if period == periods[-2]:
                        values = initial
                    if period == periods[-1]:
                        values = [x + s*scale*rng.randint(1,19) for x,s in zip(initial, signs)]
                    rows.append(dict(period=period, group=str(g), **dict(zip(fields, values))))
            rng.shuffle(rows)
            rng.shuffle(fields)
            q = (f"以「{focus}」为主，" if focus else "") + rng.choice(
                ["请找出最近两期走势相反的两项指标。", "哪两项最近一期的变化方向相反？"])
            data = dict(question=q, glossary=glossary, periods=periods,
                        units={f:"count" for f in fields}, rows=rows)
            items.append((data, (task, target)))
    rng.shuffle(items)
    order = [(i,arm,k) for i in range(len(items)) for arm in GATE["arms"] for k in range(3)]
    rng.shuffle(order)
    write(ROOT/"input.json", dict(cases=[i[0] for i in items], order=order))
    write(private/"labels.json", [i[1] for i in items])
    write(ROOT/"seal.json", dict(input=fingerprint(ROOT/"input.json"),
                                 labels=fingerprint(private/"labels.json"),
                                 design=fingerprint(ROOT/"design.json")))
    print(private)


def inputs():
    verify()
    seal = json.loads((ROOT/"seal.json").read_text())
    require(fingerprint(ROOT/"input.json") == seal["input"] and
            fingerprint(ROOT/"design.json") == seal["design"])
    bundle = json.loads((ROOT/"input.json").read_text())
    require(len(bundle["cases"]) == 48 and sorted(bundle["order"]) == sorted(
        [i,a,k] for i in range(48) for a in GATE["arms"] for k in range(3)))
    return bundle


def predict():
    bundle = inputs()
    payload = "".join(json.dumps(dict(data=bundle["cases"][i], arm=a))+"\n"
                      for i,a,_ in bundle["order"])
    proc = subprocess.run([sys.executable, "-B", "-m", "scripts.contrast_runner"],
                          input=payload, text=True, capture_output=True, check=True,
                          env={"PYTHONUTF8":"1"}, timeout=90)
    outputs = [json.loads(line) for line in proc.stdout.splitlines()]
    require(len(outputs) == len(bundle["order"]))
    write(ROOT/"predictions.json", outputs)
    write(ROOT/"predictions.sha.json", dict(outputs=fingerprint(ROOT/"predictions.json"),
                                             seal=fingerprint(ROOT/"seal.json")))


def mutations(answer):
    if answer["status"] != "verified":
        yield dict(answer, facts=[{}])
        return
    for key in ("amount","citation","period","causation"):
        item = deepcopy(answer)
        if key == "amount":
            item["facts"][0]["text"] += " 0"
        elif key == "citation":
            item["facts"][0]["receipt"] = item["facts"][1]["receipt"]
        elif key == "period":
            item["periods"].reverse()
        else:
            item["summary"]["text"] += "已证明原因。"
        yield item


def grade():
    bundle = inputs()
    seal = json.loads((ROOT/"seal.json").read_text())
    require(json.loads((ROOT/"predictions.sha.json").read_text()) == dict(
        outputs=fingerprint(ROOT/"predictions.json"), seal=fingerprint(ROOT/"seal.json")))
    labels = Path(sys.argv[2])/"labels.json"
    require(fingerprint(labels) == seal["labels"])
    answers = json.loads(labels.read_text())
    predictions = json.loads((ROOT/"predictions.json").read_text())
    judge = runpy.run_path(str(ROOT/"judge.py"))
    valid, sha = judge["valid"], judge["sha"]
    records, pairs = [], {}
    for (i, arm, k), out in zip(bundle["order"], predictions, strict=True):
        data, key = bundle["cases"][i], answers[i]
        result, reads = out.get("answer",{}), out.get("reads",[])
        ok = bool(result) and valid(data, key, result, reads)
        bad = list(mutations(result)) if ok else []
        rejected = sum(not valid(data, key, x, reads) for x in bad)
        if key[0] == "open" and ok and arm != "prefix":
            pairs.setdefault((i,k),set()).add(tuple(sorted(f["metric"] for f in result["facts"])))
        records.append(dict(i=i, arm=arm, k=k, passed=ok and rejected == len(bad),
                            rejected=rejected, mutations=len(bad), digest=sha([result,reads])))
    summary = {}
    for arm in GATE["arms"]:
        rows = [r for r in records if r["arm"] == arm]
        pred = [p for (_,a,_),p in zip(bundle["order"], predictions) if a == arm]
        stable = sum(len({r["digest"] for r in rows if r["i"]==i})==1 for i in range(48))
        passed = sum(r["passed"] for r in rows)
        summary[arm] = dict(passed=passed, attempts=len(rows), stable=stable,
            accepted=passed==144 and stable==48, errors=sum("error" in p for p in pred),
            statuses=Counter(p.get("answer",{}).get("status","error") for p in pred),
            reads=sum(len(p.get("reads",[])) for p in pred),
            median_us=median(p.get("us",0) for p in pred),
            rejected=sum(r["rejected"] for r in rows), mutations=sum(r["mutations"] for r in rows))
    summary["distinct"] = sum(len(x)==2 for x in pairs.values())
    write(ROOT/"grades.json", dict(summary=summary, records=records))
    print(json.dumps(summary))


if __name__ == "__main__":
    {"freeze":freeze, "generate":generate, "predict":predict, "grade":grade}[sys.argv[1]]()
