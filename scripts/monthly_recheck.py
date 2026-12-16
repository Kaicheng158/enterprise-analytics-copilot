"""Prespecified R1 clock and contention controls. No automatic reruns."""

import argparse
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch
from scripts import verify_monthly_brief as gate
from scripts.monthly_diagnostics import DriverFailure, clock, duration


def jump(h):
    h.auth._clock = lambda: datetime.now(UTC) + timedelta(seconds=4015)


def expired_upload(h, rows):
    @h.app.middleware("http")
    async def before_upload(request, call_next):
        if request.method == "POST" and request.url.path.endswith("/datasets"):
            jump(h)
        return await call_next(request)

    try:
        gate.browser(h, rows, "xlsx", gate.data["QUESTIONS"][1][0])
    except DriverFailure as error:
        assert error.stage == "not_ready"
    else:
        raise AssertionError("expected upload refusal")
    assert any(
        e["phase"] == "datasets" and e.get("http") == 401 and e["auth_offset"] == 4015
        for e in h.events
    )
    assert not any(e.get("parse") for e in h.events)
    assert not any(gate.observe(h).values())


def expired_submit(h):
    rows = [["month", "sales"]] + [
        [f"{2018+i//12}-{i%12+1:02d}-01", f"{i}.00"] for i in reversed(range(33))
    ]
    cols = [
        dict(name="month", kind="date", required=True),
        dict(name="sales", kind="money", required=True, unit="USD"),
    ]
    _, _, path, headers = gate.endpoint(h, rows, "xlsx", cols)
    jump(h)
    result = h.client.post(path, headers=headers, payload={"question": "销售额环比"})
    assert result.status_code == 401 and "task_id" not in result.json()
    for fmt in ("csv", "xlsx"):
        assert (
            h.client.post(
                "/product-api/v2/projects",
                headers=headers,
                payload={
                    "contract_version": "create-private-project-v2",
                    "name": "Boundary 48 " + fmt,
                },
            ).status_code
            == 401
        )
    assert not any(gate.observe(h).values())


def probe_denied(h, rows):
    from backend.datasets import persistence

    pid = h.create_project()["project_id"]

    def deny(*a, **kw):
        with patch(
            "backend.datasets.service.subprocess.run", side_effect=PermissionError
        ):
            return original(*a, **kw)

    original = persistence.parse_file
    with patch.object(persistence, "parse_file", deny):
        response = h.upload(pid, body=gate.data["encode"](rows, "csv"))
    assert (
        response.status_code == 422
        and response.json()["detail"]["code"] == "product_file_invalid"
    )
    assert any(
        e.get("stage") == "memory_probe"
        and e.get("reason") == "os"
        and e["phase"] == "persist"
        for e in h.events
    )
    assert not any(gate.observe(h).values())


def run(out):
    from scripts.migrate import connect_kwargs

    assert connect_kwargs()["host"] in {"localhost", "127.0.0.1", "::1"}
    seed = Path("eval/evidence/monthly-brief-v1/synthetic-seed.txt").read_text().strip()
    rows = gate.data["sample"](seed, 1, 0)
    assert (
        gate.data["manifest"](seed)
        == json.loads((gate.root / "gate.json").read_text())["inputs"]
    )
    out.mkdir()
    process = None
    with (out / "controls.jsonl").open("x") as log, (out / "parallel.log").open(
        "x"
    ) as db:
        try:
            gate.H.setUpClass()
            for case in (
                "expired_upload",
                "expired_submit",
                "probe_denied",
                "parallel1",
                "parallel2",
                "parallel3",
            ):
                h = gate.H("runTest")
                ok = False
                obs = {}
                try:
                    gate.setup(h)
                    if case == "parallel1":
                        process = subprocess.Popen(
                            [
                                sys.executable,
                                "-B",
                                "-m",
                                "unittest",
                                "-v",
                                "tests.db.test_monthly_brief",
                            ],
                            stdout=db,
                            stderr=db,
                        )
                    start = clock()
                    if case == "expired_upload":
                        expired_upload(h, rows)
                    elif case == "expired_submit":
                        expired_submit(h)
                    elif case == "probe_denied":
                        probe_denied(h, rows)
                    else:
                        assert process.poll() is None
                        obs = gate.browser(
                            h, rows, "xlsx", gate.data["QUESTIONS"][1][0]
                        )
                        obs.update(duration(start))
                        assert gate.judge["business"](rows, 1, obs) and obs["message"]
                        assert (
                            0 < obs["calendar"] <= 120
                            and abs(obs["calendar"] - obs["seconds"]) < 1
                        )
                    ok = True
                finally:
                    print(
                        json.dumps(
                            dict(
                                case=case,
                                ok=ok,
                                obs=obs,
                                trace=getattr(h, "events", []),
                            )
                        ),
                        file=log,
                        flush=True,
                    )
                    print(case, ok, flush=True)
                    h.doCleanups()
        finally:
            gate.H.doClassCleanups()
            if process:
                assert process.wait(timeout=180) == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    if not __debug__:
        raise RuntimeError("optimization disabled")
    run(parser.parse_args().out)
