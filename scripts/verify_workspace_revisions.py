"""Independent browser and PostgreSQL checks for the two Workspace journeys."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from scripts import verify_monthly_brief as gate
from scripts.demo_monthly_brief import disposable, sample
from scripts.monthly_diagnostics import clock, duration, read_frame


def fixture(change):
    rows = sample()
    if change:
        rows[-2][1] = "800"
    for row in rows[1:]:
        row[1] += ".00"
    return rows


def verify(h, event, rows, filename, number):
    expected = gate.judge["expected"](rows)
    assert event["visible"] == expected and event["limited"] and event["redacted"]
    assert event["lines"] == ["46、47", "48、49"]
    for field in ("caption", "source"):
        assert filename + " · 修订 " + str(number) in event[field]
    with h.connections() as conn:
        row = conn.execute(
            """
          SELECT b.project_id, e.plan_json->'binding'->>'dataset_revision_id',
            e.plan_json->>'normalized_sha256',e.status,b.state,
            e.plan_json->>'authorization_version'=b.authorization_version::text
          FROM agent_runtime.executions e
          JOIN product_auth.project_task_bindings b USING(execution_id)
          WHERE e.execution_id=%s""",
            (event["task"],),
        ).fetchone()
        receipts = conn.execute(
            """SELECT output_sha256 FROM agent_runtime.step_receipts
          WHERE status='succeeded' AND execution_id=%s""",
            (event["task"],),
        ).fetchall()
    assert (
        row[1] == event["revision"]
        and row[1] in event["proof"]
        and row[2] in event["proof"]
    )
    assert row[3:] == ("completed", "active", True)
    assert len(receipts) == 2 and all(r[0] in event["proof"] for r in receipts)
    return row[0]


def journey(fmt, write):
    first, second = fixture(False), fixture(True)
    name = "first." + fmt
    other = "next." + ("xlsx" if fmt == "csv" else "csv")
    with disposable() as h, tempfile.TemporaryDirectory() as directory:
        for file, rows in ((name, first), (other, second)):
            (Path(directory) / file).write_bytes(
                gate.data["encode"](rows, file.split(".")[1])
            )
        (Path(directory) / "invalid.csv").write_bytes(b"wrong,column\ninvalid,data\n")
        client = gate.AsgiClient(h.app)
        h.register(client, "owner@example.com")
        h.register(gate.AsgiClient(h.app), "other@example.com")
        principal = h.app.state.auth_service.require_principal(
            client.cookie.split("=", 1)[1]
        )[0]
        with gate.local_server(h), subprocess.Popen(
            ["node", "scripts/monthly_brief_browser.cjs", directory, "workspace"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:
            try:
                start = clock()
                print(
                    json.dumps(dict(file=name, pwd=gate.PASSWORD)),
                    file=proc.stdin,
                    flush=True,
                )
                for index in (1, 2, "before", 3, 4, 5, 6, 7, 8):
                    event = read_frame(proc.stdout)
                    assert event["step"] == index
                    counts = gate.observe(h)
                    n = 1 if index in (1, 2, "before") else 2
                    assert counts == dict(jobs=n, bindings=n, tools=n, receipts=2 * n)
                    if index in (1, 2, 3, 5, 6, 7):
                        changed = index == 5
                        pid = verify(
                            h,
                            event,
                            second if changed else first,
                            other if changed else name,
                            2 if changed else 1,
                        )
                        if index == 1:
                            original = event["task"]
                        if index == 3:
                            new = event["other"]
                            assert pid == verify(h, new, second, other, 2)
                            assert new["task"] != original
                        assert event["task"] == (new["task"] if changed else original)
                        if index == 7:
                            h.app.state.product_dataset_service._authorization.revoke_project(
                                principal, pid
                            )
                    print("continue", file=proc.stdin, flush=True)
                    if index == 8:
                        assert proc.wait(timeout=10) == 0
                    if index != "before":
                        elapsed = duration(start)
                        assert all(0 < value <= 120 for value in elapsed.values())
                        write(fmt=fmt, step=index, ok=True, **counts, **elapsed)
                        start = clock()
            finally:
                if proc.poll() is None:
                    proc.stdin.close()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.terminate()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("optimization disabled")

    def fingerprint():
        digest = hashlib.sha256(gate.fingerprint().encode())
        for file in (
            "scripts/verify_workspace_revisions.py",
            "scripts/workspace_browser.cjs",
            "scripts/demo_monthly_brief.py",
            "docs/workspace-revisions-gate.md",
        ):
            digest.update(Path(file).read_bytes())
        return digest.hexdigest()

    lock = fingerprint()
    passed = 0
    with args.out.open("x") as log:

        def write(**record):
            nonlocal passed
            if record.get("ok"):
                passed += 1
            print(json.dumps(record, sort_keys=True), file=log, flush=True)

        write(lock=lock)
        for fmt in ("csv", "xlsx"):
            begin = passed
            try:
                journey(fmt, write)
            except Exception as error:
                print(fmt, type(error).__name__, flush=True)
                for step in range(passed - begin + 1, 9):
                    write(
                        fmt=fmt,
                        step=step,
                        ok=False,
                        error=(
                            type(error).__name__
                            if step == passed - begin + 1
                            else "blocked"
                        ),
                    )
        assert lock == fingerprint()
        write(total=16, passed=passed)
    if passed != 16:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
