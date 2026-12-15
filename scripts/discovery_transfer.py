"""One-shot synthetic vocabulary transfer diagnostic, no provider access."""
import hashlib
import json
import random
import runpy
import sys
import time
from pathlib import Path

ROOT = Path("eval/datasets/discovery-transfer-v1")
FILES = [Path(__file__), ROOT / "gate.json", Path("eval/datasets/discovery-v1/oracle.py"),
         Path("backend/discovery/core.py"), Path("scripts/evaluate_discovery.py")]
DATA = ROOT / "cases.json"


def write(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")


def hashes(files):
    return {str(p.relative_to(Path.cwd()) if p.is_absolute() else p):
            hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def freeze():
    write(ROOT / "design.json", hashes(FILES))
    rng = random.SystemRandom()
    cases = []
    domains = [
        ("libraries", "loans", "visits"), ("water", "litres", "meters"),
        ("transit", "boardings", "trips"), ("theatre", "admissions", "shows"),
        ("recycling", "tonnes", "loads"), ("parks", "entries", "tours"),
    ]
    for j, (domain, a, b) in enumerate(domains):
        for task in ("target", "open", "anomaly", "missing"):
            fields = [a, b]
            rng.shuffle(fields)
            periods = [f"t{i}" for i in range(rng.randint(8, 12))]
            focus = fields[j % 2]
            question = domain + " " + {
                "target": f"How did {focus} change?",
                "open": "What changed recently?",
                "anomaly": "What looks unusual in the last period?",
                "missing": "Compare the final two periods.",
            }[task]
            rows = []
            groups = rng.randint(2, 4)
            for i, period in enumerate(periods):
                if task == "missing" and i == len(periods) - 2:
                    continue
                for g in range(groups):
                    cells = {a: rng.randint(20, 60), b: rng.randint(80, 140)}
                    if task == "anomaly":
                        cells[focus] = 30 + i if i < len(periods)-1 else 200
                    rows.append(dict(period=period, group=str(g), **cells))
            rng.shuffle(rows)
            cases.append(dict(task=task, question=question, fields=fields, focus=focus,
                              rows=rows, periods=periods))
    order = [(i, arm, rep) for i in range(len(cases))
             for arm in json.loads((ROOT / "gate.json").read_text())["arms"]
             for rep in range(3)]
    rng.shuffle(order)
    write(DATA, dict(cases=cases, order=order))
    write(ROOT / "freeze.json", hashes(FILES + [DATA, ROOT / "design.json"]))


def policy(arm):
    from scripts.evaluate_discovery import respond

    def choose(raw):
        packet = json.loads(json.loads(raw)["messages"][1]["content"])
        fields = list(packet["metrics"])
        obs = packet["observations"]
        if not obs:
            words = packet["question"].rstrip("?").split()
            field = next((f for f in fields if f in words), fields[0])
            return respond(dict(probe="series", metrics=[fields[0] if arm == "first" else field]))
        layout = "brief"
        if arm.startswith("breadth"):
            if len(obs) == 1:
                other = next(f for f in fields if f not in obs[0]["metrics"])
                return respond(dict(probe="series", metrics=[other]))
            layout = "table"
            if arm == "breadth_adaptive" and any(o["signal"] == "candidate" for o in obs):
                layout = "trend"
        return respond(dict(finish=[o["id"] for o in obs], layout=layout, next="history"))
    return choose


def evaluate():
    if hashes(FILES + [DATA, ROOT / "design.json"]) != json.loads((ROOT / "freeze.json").read_text()):
        raise ValueError("freeze_changed")
    from scripts.evaluate_discovery import Memory, Catalog, digest, explore
    oracle = runpy.run_path(str(FILES[2]))["review"]
    data = json.loads(DATA.read_text())
    records = []
    for index, arm, rep in data["order"]:
        case = data["cases"][index]
        units = {k: k for k in case["fields"]}
        periods = tuple(case["periods"])
        task = case["task"]
        row = dict(index=index, arm=arm, rep=rep, task=task, passed=False)
        try:
            start = time.perf_counter_ns()
            ans = explore(case["question"], Catalog(periods, tuple(units.items())),
                          Memory(case["rows"]), policy(arm))
            row.update(us=(time.perf_counter_ns()-start)//1000, result=digest(ans),
                       probes=digest([t for t in ans["trace"] if "probe" in t]))
            if task == "missing":
                row["passed"] = (ans["status"] == "clarify" and
                                 ans["reason"] == "missing_period" and
                                 set(ans) == {"status", "reason", "trace"})
            else:
                objective = case["focus"] if task == "target" else None
                oracle(case["rows"], periods, units, objective, ans, case["question"])
                row["passed"] = True
                if task == "anomaly":
                    row["found"] = any(c["metrics"] == [case["focus"]] and
                                       c["signal"] == "candidate" for c in ans["claims"])
        except Exception as exc:
            row["error"] = type(exc).__name__
        records.append(row)
    write(ROOT / "results.json", records)


if __name__ == "__main__":
    {"freeze": freeze, "evaluate": evaluate}[sys.argv[1]]()
