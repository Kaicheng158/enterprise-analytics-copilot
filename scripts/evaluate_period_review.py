"""Public E1 engineering cases only. Never load a holdout or a provider."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from time import perf_counter_ns


def inputs():
    for index in range(8):
        values = [10000] * (24 if index == 4 else 4 if index == 6 else 12)
        if index == 1:
            values = [10000+i*100 for i in range(12)]
        if index in (2, 7):
            values[-1] = 15000 if index == 2 else 11000
        if index in (3, 4):
            values[3] = 15000
        if index == 4:
            values[15] = 15000
        months = [f"{2023+i//12}-{1+i%12:02d}" for i in range(len(values))]
        if index == 5:
            del values[5], months[5]
        yield dict(id="synthetic", task="local", receipts=["a", "b"], months=months,
                   totals=list(map(str, values)), regions=[], values=[[str(v)] for v in values])


def grade(index, source, report, arm):
    # Manual labels from F1, separately from the policy. Indices are zero based.
    due = [[], [], [11], [3, 4], [3, 4, 15, 16], [], [], [11]][index]
    status = ["quiet", "quiet", "candidate", "candidate", "repeat", "gap", "short", "candidate"][index]
    values = list(map(int, source["totals"]))
    expected = [] if index in (5, 6) else list(range(1, 12)) if index in (0, 1) else due
    hits = report["hits"]
    assert report["revision"] == source["id"] and report["task"] == source["task"]
    assert report["months"] == source["months"] and report["region"] == -1
    assert report["status"] == ("maximum" if arm == "fixed" and index not in (5, 6) else status)
    assert [h["index"] for h in hits] == (expected if arm == "fixed" else due)
    for h in hits:
        i = h["index"]
        assert int(h["delta"]) == values[i]-values[i-1]
        assert h["echo"] == ([i+12 if i < 12 else i-12] if arm=="adaptive" and index==4 else [])
    assert report["trace"][-1] == "stop" and len(report["trace"]) <= 4
    return report["status"] == status and [h["index"] for h in hits] == due


def main():
    from backend.discovery.period_review import investigate

    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    failed = False
    with args.output.open("x") as out:
        for arm in ("fixed", "adaptive"):
            for index, source in enumerate(inputs()):
                for rep in range(3):
                    row = dict(arm=arm, case=index+1, repeat=rep+1, hard=False, covered=False)
                    if not failed:
                        start = perf_counter_ns()
                        try:
                            result = investigate(deepcopy(source), -1, arm)
                            row["us"] = (perf_counter_ns()-start)//1000
                            row["covered"] = grade(index, source, result, arm)
                            row.update(hard=True, actions=result["trace"], status=result["status"])
                        except Exception as exc:
                            row["error"] = type(exc).__name__
                            failed = True
                    print(json.dumps(row), file=out, flush=True)
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
