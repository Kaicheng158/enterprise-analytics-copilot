"""Seal before running. The selector never receives grading metadata."""
import copy
import hashlib
import json
from pathlib import Path
import random
import runpy
import sys
import time

ROOT = Path("eval/datasets/discovery-pairs-v1")
FILES = [Path("scripts/discovery_pairs.py"), Path("scripts/check_discovery_pairs.py"), ROOT/"gate.json", ROOT/"oracle.py",
         Path("backend/discovery/brief.py"), Path("backend/discovery/core.py"),
         Path("scripts/evaluate_discovery.py")]
GATE = json.loads((ROOT/"gate.json").read_text())


def write(name, value):
    with (ROOT/name).open("x") as stream:
        json.dump(value, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")


def hashes(files):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def freeze():
    write("design.json", hashes(FILES))
    rng = random.SystemRandom()
    cases = []
    for domain, labels, units in [
        ("林场", ["栽植量", "用水量", "养护时长"], ["trees", "litres", "hours"]),
        ("展馆", ["入场人次", "讲解场次", "预订量"], ["visits", "talks", "bookings"]),
        ("印刷", ["成品页数", "耗纸量", "运行时间"], ["pages", "sheets", "minutes"]),
        ("剧团", ["彩排次数", "上座人数", "演出场次"], ["rehearsals", "people", "shows"]),
        ("机场", ["托运行李", "离港航班", "旅客量"], ["bags", "flights", "people"]),
        ("农场", ["采摘重量", "用电量", "用工时长"], ["kg", "kWh", "hours"]),
    ]:
        for task in ("open", "alias", "flat", "missing"):
            names = rng.sample(["col_" + chr(i) for i in range(97,123)], 3)
            glossary = dict(zip(labels, names))
            catalog = dict(zip(names, units))
            rng.shuffle(names)
            label = rng.choice(labels)
            q = {"alias": f"先说明{label}怎么变了，再选另一项作对照。",
                 "open": "找两项走势相反的指标，下一步可以怎么查？",
                 "flat": "选两项指标比较最近两期。",
                 "missing": "比较最近两期。"}[task]
            periods = [f"p{i}" for i in range(rng.randint(3, 7))]
            signs = [1, -1, rng.choice([-1, 1])] if task != "flat" else [0, 0, 1]
            rng.shuffle(signs)
            rows = []
            for g in range(rng.randint(2, 5)):
                prior = [rng.randint(50, 400) for _ in names]
                for p in periods:
                    if task == "missing" and p == periods[-2]:
                        continue
                    values = [rng.randint(50, 400) for _ in names]
                    if p == periods[-2]:
                        values = prior
                    if p == periods[-1]:
                        values = [x+s*rng.randint(1, 35) for x, s in zip(prior, signs)]
                    rows.append(dict(period=p, group=str(g), **dict(zip(names, values))))
            rng.shuffle(rows)
            data = dict(question=domain+"，"+q, glossary=glossary, rows=rows, periods=periods,
                        units={n: catalog[n] for n in names})
            cases.append(dict(task=task, target=glossary[label] if task == "alias" else None,
                              input=data))
    schedule = [(i, arm, rep) for i in range(len(cases)) for arm in GATE["arms"]
                for rep in range(3)]
    rng.shuffle(schedule)
    write("cases.json", dict(cases=cases, schedule=schedule))
    write("freeze.json", hashes(FILES+[ROOT/"design.json", ROOT/"cases.json"]))


def policy(arm, glossary):
    from scripts.evaluate_discovery import respond

    def choose(raw):
        p = json.loads(json.loads(raw)["messages"][1]["content"])
        obs = p["observations"]
        fields = list(p["metrics"])
        if len(obs) < (2 if arm == "first_two" else 3):
            return respond(dict(probe="series", metrics=[fields[len(obs)]]))
        if arm != "first_two":
            if arm == "late":
                obs.reverse()
            target = next((name for word, name in glossary.items() if word in p["question"]), None)
            obs.sort(key=lambda c: c["metrics"][0] != target)
            opposite = next((o for o in obs[1:] if {o["direction"], obs[0]["direction"]}
                             == {"up", "down"}), obs[1])
            obs = [obs[0], opposite]
        return respond(dict(finish=[o["id"] for o in obs], layout="brief", next="history"))
    return choose


def run_case(data, arm):
    from backend.discovery.brief import explore_brief
    from scripts.evaluate_discovery import Catalog, Memory
    catalog = Catalog(tuple(data["periods"]), tuple(data["units"].items()))
    return explore_brief(data["question"], catalog, Memory(data["rows"]),
                         policy(arm, data["glossary"]))


def evaluate():
    if hashes(FILES+[ROOT/"design.json", ROOT/"cases.json"]) != json.loads(
            (ROOT/"freeze.json").read_text()):
        raise ValueError("freeze_changed")
    oracle = runpy.run_path(str(ROOT/"oracle.py"))
    data = json.loads((ROOT/"cases.json").read_text())
    log = []
    for index, arm, rep in data["schedule"]:
        case = data["cases"][index]
        rec = dict(case=index, arm=arm, rep=rep, passed=False, rejected=0)
        try:
            start = time.perf_counter_ns()
            ans = run_case(case["input"], arm)
            rec["us"] = (time.perf_counter_ns()-start)//1000
            rec["hash"] = oracle["sha"](ans)
            rec["pair"] = oracle["grade"](case, ans)
            if rec["pair"]:
                for key in ("text", "receipt", "interpretation"):
                    changed = copy.deepcopy(ans)
                    if key == "interpretation":
                        changed[key]["text"] += "确定因果。"
                    elif key == "text":
                        changed["facts"][0][key] = changed["facts"][0][key].replace(" 从 ", " 从 9")
                    else:
                        changed["facts"][0][key] = "0"*64
                    try:
                        oracle["grade"](case, changed)
                    except ValueError:
                        rec["rejected"] += 1
                if rec["rejected"] != 3:
                    raise ValueError("mutation")
            rec["passed"] = True
        except Exception as exc:
            rec["failure"] = str(exc) if type(exc) is ValueError and str(exc) in (
                "lead", "divergence", "ids", "facts", "missing", "mutation", "interpretation"
            ) else type(exc).__name__
        log.append(rec)
    write("results.json", log)


if __name__ == "__main__":
    {"freeze": freeze, "evaluate": evaluate}[sys.argv[1]]()
