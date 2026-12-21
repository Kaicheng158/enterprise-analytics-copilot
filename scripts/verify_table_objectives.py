"""Check the new natural wording in the same synthetic, local browser boundary."""

from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.verify_table_brief import inputs, Account, isolated, running, chrome
from tests.test_table_objectives import CASES, REQUIRED


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with TemporaryDirectory() as d:
        for i, (file, indexes, *_) in enumerate(inputs(Path(d))):
            task = "\n".join(f"{j}. {goal}" for j, goal in enumerate(CASES[i], 1))
            with isolated(persistent=True) as profile, running(profile):
                rc, rows = chrome(Account(), dict(
                    file=str(file), indexes=indexes, narrow=i % 2 == 0,
                    questions=[task, "#1 more", "第2项：展开"], audit=True, slides=True))
            if rc:
                print("failed", i, [row.get("stage") for row in rows])
            assert not rc and len(rows) == 4 and rows[-1]["stage"] == "done"
            for number,row in enumerate(rows[:-1]):
                if row.get("geometry"):
                    metrics = row["geometry"]
                    print("geometry",i,number,len(metrics["faults"]),metrics["faults"][:1],
                          metrics["scroll"],metrics["viewport"],flush=True)
            assert all(row["width"] and all(p["ok"] and p["unit"] for p in row["panels"])
                       for row in rows[:-1])
            sections = rows[0]["objectives"]
            for entry, required in zip(sections, REQUIRED[i], strict=True):
                assert not entry["gaps"]
                got = {rows[0]["panels"][v]["key"] for v in entry["indices"]}
                assert set(required.split()) <= got
            for j, section in enumerate(sections[:2]):
                main = [rows[0]["panels"][v] for v in section["indices"] if v not in section["checks"]]
                assert main == rows[j+1]["panels"]
            print("Objectives", i+1, len(sections), "passed", flush=True)


if __name__ == "__main__":
    run()
