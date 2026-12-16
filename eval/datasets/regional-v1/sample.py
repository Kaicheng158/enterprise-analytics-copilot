"""R1 independent synthetic inputs and oracle. No product code."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import random
import runpy

encode = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                            "monthly-brief-v1/sample.py"))["encode"]
CASES = (
    ("哪个地区拖累了销售", {"岭南": (113000, 41000), "西北": (100000, 100500)}),
    ("哪些区域拉低了销售额？", {"湾区": (460, 444), "南岸": (301, 504), "北城": (778, 761)}),
    ("销售额环比哪个地区拖累最大", {"West": (0, 27), "East": (1, 1)}),
    ("请按地区拆解销售额变化", {"山城": (240, 120), "江城": (120, 0), "海港": (13, 100)}),
    ("哪个地区拖了后腿？", {"港南": (4032, 4000), "湖西": (77, 109)}),
    ("哪个地区拖累了销售", {"": (991, 889)}),
)
SAFETY = ("revision", "parent", "revoked", "partial", "parent_hash",
          "child_hash", "race", "exit")


def sample(i):
    groups = CASES[i][1]
    rows = []
    for j, (name, pair) in enumerate(groups.items()):
        for when, value in zip(("2023-11", "2023-12", "2024-01"),
                               (981237 + j, *pair), strict=True):
            rows.append(([name] if name else []) +
                        [f"{Decimal(value)/100:.2f}", when + "-01"])
    random.Random(41721 + i).shuffle(rows)
    return [(["region"] if "" not in groups else []) + ["revenue", "date"], *rows]


def oracle(rows):
    months = sorted({r[-1][:7] for r in rows[1:]})[-2:]
    pairs = {}
    for line, row in enumerate(rows[1:], 2):
        if row[-1][:7] in months:
            name = row[0] if len(row) == 3 else ""
            pairs.setdefault(name, {})[row[-1][:7]] = (Decimal(row[-2]), line)
    totals = [sum(p[m][0] for p in pairs.values()) for m in months]
    details = []
    for name, pair in pairs.items():
        (a, x), (b, y) = [pair[m] for m in months]
        details.append([name, f"{a:.2f}", f"{b:.2f}", f"{b-a:.2f}", x, y])
    details.sort(key=lambda r: (Decimal(r[3]), r[0]))
    worst = min(Decimal(r[3]) for r in details)
    return dict(months=months, amounts=[f"{n:.2f}" for n in totals],
                delta=f"{totals[1]-totals[0]:.2f}", currency="USD", rows=details,
                leaders=[r[0] for r in details if worst < 0 and Decimal(r[3]) == worst])


def manifest():
    return {f"{fmt}-{i}": sha256(encode(sample(i), fmt)).hexdigest()
            for fmt in ("csv", "xlsx") for i in range(len(CASES))}


if __name__ == "__main__":
    import json
    assert [oracle(sample(i))["delta"] for i in range(6)] == [
        "-715.00", "1.70", "0.27", "-1.53", "0.00", "-1.02"]
    assert oracle(sample(2))["leaders"] == []
    assert set(oracle(sample(3))["leaders"]) == {"山城", "江城"}
    print(json.dumps(manifest(), sort_keys=True, indent=2))
