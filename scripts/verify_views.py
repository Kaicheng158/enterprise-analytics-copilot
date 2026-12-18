"""V1. Synthetic exact-task presentation checks using a disposable loopback database."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import time
import traceback
from unittest.mock import patch
from uuid import UUID

from scripts.verify_history import create, project
from scripts.verify_regions import Client, counts, data, disposable, live, PASSWORD
from scripts.monthly_diagnostics import read_frame
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime


def sample(size):
    if size == 2:
        return data["sample"](0)
    return [["region", "revenue", "date"]] + [
        [f"R{i:02}", f"{i*m}.00", f"2024-0{m}-01"]
        for i in range(1, size + 1) for m in (1, 2)
    ]


def snapshot(h):
    with h.connections() as db:
        return db.execute("""SELECT e.execution_id, e.state_version, r.step_id,
            r.output_sha256, r.finished_at FROM agent_runtime.executions e
            JOIN agent_runtime.step_receipts r USING(execution_id) ORDER BY 1,3""").fetchall()


def journey(fmt, steps):
    denied = set()
    with disposable(lambda user, ctx, name: name not in denied) as h, live(h):
        client = Client(h)
        pid = project(client, "Views")
        principal = h.app.state.auth_service.require_principal(client.cookie.split("=", 1)[1])[0]
        cases = []
        for size in (2, 32, 33):
            rows = sample(size)
            base = client.upload(pid, rows, fmt)
            parent = create(client, base, "销售额环比")
            child = create(client, base + "/" + parent + "/regions", "哪个地区拖累了销售")
            latest = create(client, base, "销售额环比") if size == 2 else parent
            cases.append(dict(revision=base.split("/")[-2], parent=parent, child=child,
                              latest=latest, expected=data["oracle"](rows)))
        counts(h, 7)
        before = snapshot(h)
        for case in cases:
            case["hashes"] = [row[3] for row in before if str(row[0]) in (case["parent"], case["child"])]
            case["parent_hashes"] = [row[3] for row in before if str(row[0]) == case["parent"]]
            assert len(case["hashes"]) == 4 and len(case["parent_hashes"]) == 2
        # Observe the original durable snapshots and forbid tool execution throughout UI use.
        with patch.object(AuthorizedDatasetAnalysisRuntime, "aggregate",
                          side_effect=AssertionError("unexpected aggregate")) as aggregate, \
                tempfile.TemporaryDirectory() as folder, subprocess.Popen(
                    ["node", "scripts/monthly_brief_browser.cjs", folder, "views"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            try:
                print(json.dumps(dict(pwd=PASSWORD, views=dict(fmt=fmt, pid=pid, cases=cases))),
                      file=proc.stdin, flush=True)
                for step in range(1, 9):
                    if step == 8:
                        assert read_frame(proc.stdout) == {"ready": "revoke"}
                        h.app.state.product_dataset_service._authorization.revoke_project(principal, UUID(pid))
                        print("revoked", file=proc.stdin, flush=True)
                    assert read_frame(proc.stdout) == {"step": step}
                    if step == 7:
                        denied.add("R01")
                        print("restricted", file=proc.stdin, flush=True)
                    if step == 8:
                        assert proc.wait(timeout=10) == 0
                        aggregate.assert_not_called()
                        assert before == snapshot(h)
                        counts(h, 7)
                    steps.append(step)
            finally:
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    total = 0
    with args.output.open("x") as log:
        for fmt in ("csv", "xlsx"):
            steps = []
            error = None
            started = time.monotonic()
            try:
                journey(fmt, steps)
                assert time.monotonic() - started <= 240
            except Exception as exc:
                traceback.print_exc()
                error = type(exc).__name__
                if len(steps) == 8:
                    steps.pop()
            total += len(steps)
            result = dict(fmt=fmt, passed=steps, error=error, seconds=round(time.monotonic()-started, 3))
            print(json.dumps(result), file=log, flush=True)
            print(result, flush=True)
    raise SystemExit(int(total != 16))


if __name__ == "__main__":
    main()
