"""U1 negative controls. Never target an existing instance or accept an external address."""
import json
from pathlib import Path
import sys
import time


def check(profile, row, case):
    from contextlib import nullcontext
    from unittest.mock import patch
    from backend.datasets.parser import ParseFailure
    from scripts.studio_restart_checks import Fixtures, Session
    from scripts.verify_regions import counts, data
    from scripts.verify_history import project
    from scripts.upload_observer import upload

    owner = Session(Fixtures)
    pid = project(owner, "U1")
    base = "/product-api/v2/projects/" + pid
    path = base + "/datasets"
    with upload(row, 1):
        first = owner.upload(pid, data["sample"](0), "csv").removesuffix("/briefs")
    used = owner.call(base)["used_bytes"]
    assert used > 0 and owner.call(first)["state"] == "ready"
    source = data["encode"](data["sample"](1), "csv")
    headers = {"Content-Type": "text/csv", "X-Dataset-Metadata": Fixtures.metadata(filename="sales.csv")}
    injection = nullcontext()
    if case == "normal":
        status, code, phases = None, "ok", ["validation", "persistence"]
    elif case == "origin":
        headers["Origin"] = "http://127.0.0.1:1"
        status, code, phases = 403, "product_cross_site", []
    elif case == "invalid":
        source = b"\0\xff"
        status, code, phases = 422, "product_file_invalid", ["validation"]
    elif case == "validation":
        fault = ParseFailure("worker_failure")
        fault.worker_stage, fault.worker_reason = "receive", "eof"
        injection = patch("backend.product_facade.datasets.parse_file", side_effect=fault)
        status, code, phases = 503, "product_validation_unavailable", ["validation"]
    else:
        injection = patch("backend.datasets.persistence.parse_file", side_effect=ParseFailure("parse_timeout"))
        status, code, phases = 503, "product_persistence_parse_unavailable", ["validation", "persistence"]
    try:
        with injection as mock, upload(row, 2):
            reply = owner.call(path, source, headers=headers, expected=(200, 201))
    except AssertionError as exc:
        assert status and exc.args == ((status, (200, 201)),)
    else:
        assert status is None and owner.call(path+"/"+reply["dataset_revision_id"])["state"] == "ready"
    if mock is not None:
        mock.assert_called_once()
    one, two = row["uploads"]
    assert one["result"] == "ok" and one["status"] == one["server"]["status"] in (200, 201)
    assert two["status"] == two["server"]["status"] and two["result"] == code
    assert two["status"] == status if status else two["status"] in (200, 201)
    assert [p["phase"] for p in two["parses"]] == phases
    if case == "validation":
        p = two["parses"][0]
        assert (p["result"], p["worker_stage"], p["worker_reason"]) == ("worker_failure", "receive", "eof")
    if case == "persistence":
        assert [p["result"] for p in two["parses"]] == ["ok", "parse_timeout"]
    for event in (one, two):
        for item in event["parses"]:
            if item["result"] == "ok":
                assert item["entry_cpu_ms"] > 0 and item["entry_kib"] > 0 and "exit" in item
    assert owner.call(first)["state"] == "ready"
    assert len(owner.call(path)["revisions"]) == (1 if status else 2)
    if status:
        assert owner.call(base)["used_bytes"] == used
    counts(profile, 0)


def main():
    from scripts.studio_restart_checks import fresh
    from scripts.wake_observer import observed

    if not __debug__:
        raise RuntimeError("Assertions required")
    total = 0
    with Path(sys.argv[1]).open("x") as out:
        for case in ("normal", "origin", "invalid", "validation", "persistence"):
            row = dict(case=case, passed=[])
            start = time.monotonic()
            try:
                with fresh() as profile, observed(profile, row):
                    check(profile, row, case)
                assert time.monotonic()-start <= 240
                row["passed"].append(1)
                total += 1
            except Exception as exc:
                import traceback
                row["error"] = type(exc).__name__
                print([(Path(frame.filename).name, frame.lineno) for frame in traceback.extract_tb(exc.__traceback__)])
            row["seconds"] = round(time.monotonic()-start, 3)
            print(json.dumps(row), file=out, flush=True)
    raise SystemExit(int(total != 5))


if __name__ == "__main__":
    main()
