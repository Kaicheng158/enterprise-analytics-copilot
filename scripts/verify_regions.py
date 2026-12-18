"""Frozen R1. Run with -B from the repository root, with a new local output path."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from http.client import HTTPConnection
import json
import multiprocessing
import os
import sys
from pathlib import Path
import runpy
import subprocess
import tempfile
import threading
import time
import traceback
from unittest.mock import patch
from uuid import UUID, uuid4

import uvicorn

from backend.product_facade.models import ProductFacadeSettings
from backend.product_facade.regional import RegionalBrief
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
from scripts.region_demo import disposable, ORIGIN
from scripts.verify_monthly_brief import interrupt, observe, PASSWORD

ROOT = Path("eval/datasets/regional-v1")
data = runpy.run_path(str(ROOT / "sample.py"))


@contextmanager
def live(h):
    trace = os.getenv("EAC_LOCAL_TRACE") == "1"
    if trace:
        from scripts.monthly_diagnostics import diagnostics
        h.auth = h.app.state.auth_service
        diagnostics(h)
    server = uvicorn.Server(uvicorn.Config(
        h.app, host="127.0.0.1", port=8796, proxy_headers=False,
        access_log=False, log_level="error",
    ))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if not thread.is_alive():
                raise RuntimeError("port unavailable")
            if server.started:
                yield
                return
            time.sleep(.05)
        raise TimeoutError("startup")
    finally:
        server.should_exit = True
        thread.join(15)
        if trace:
            h.doCleanups()
            failures = [event for event in h.events if event.get("http", 200) == 422
                        or event.get("parse", "ok") != "ok"]
            print("local_trace", json.dumps(dict(events=len(h.events), failures=failures)),
                  file=sys.stderr, flush=True)
        assert not thread.is_alive()


class Client:
    port, origin = 8796, ORIGIN
    cookie = csrf = ""

    def __init__(self, h, account="owner@example.com"):
        self.h = h
        self.csrf = self.call("/auth-api/register", h.registration(account),
                              expected=(201,))["csrf_token"]

    def call(self, path, body=None, *, key=None, headers=None, expected=(200,)):
        with_connection = HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            opts = {"Origin": self.origin, "Cookie": self.cookie, "X-CSRF-Token": self.csrf,
                    "Idempotency-Key": key or str(uuid4()), "Content-Type": "application/json"}
            payload = body if isinstance(body, bytes) or body is None else json.dumps(body)
            with_connection.request("GET" if body is None else "POST", path, payload,
                                    dict(opts, **(headers or {})))
            response = with_connection.getresponse()
            if not self.cookie:
                self.cookie = response.getheader("Set-Cookie").split(";")[0]
            assert response.status in expected, (response.status, expected)
            return json.loads(response.read())
        finally:
            with_connection.close()

    def upload(self, pid, rows, fmt):
        meta = self.h.metadata(filename="sales." + fmt)
        mime = "text/csv" if fmt == "csv" else (
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        root = "/product-api/v2/projects/" + pid + "/datasets"
        obj = self.call(root, data["encode"](rows, fmt), headers={
            "Content-Type": mime, "X-Dataset-Metadata": meta}, expected=(200, 201))
        return root + "/" + obj["dataset_revision_id"] + "/briefs"

    def complete(self, path):
        for _ in range(100):
            obj = self.call(path)
            if obj["status"] == "completed":
                return obj["report"]
            assert obj["status"] in ("queued", "running", "pending"), obj["status"]
            time.sleep(.1)
        raise TimeoutError("completion")


def check_report(report, rows):
    expected = data["oracle"](rows)
    for key, value in expected.items():
        assert report[key] == value, key
    parts = [row[3] for row in expected["rows"]]
    equation = parts[0] + "".join(
        (" − " + v[1:]) if v.startswith("-") else (" + " + v) for v in parts[1:])
    assert report["equation"] == expected["delta"] + " = " + equation
    assert sum(Decimal(v) for v in parts) == Decimal(expected["delta"])


def counts(h, n):
    assert observe(h) == dict(jobs=n, bindings=n, tools=n, receipts=2*n), observe(h)


def recover(h, principal, pid, rev, parent, task, path, client):
    ds = h.app.state.product_dataset_service
    proc = multiprocessing.get_context("spawn").Process(
        target=interrupt, args=(h.database, ds._settings, ProductFacadeSettings(
            enabled=True, allowed_origin=ORIGIN), principal, pid, rev, task, parent))
    proc.start()
    proc.join(35)
    if proc.is_alive():
        proc.terminate()
        proc.join()
        raise TimeoutError("exit")
    assert proc.exitcode == 73 and observe(h)["receipts"] == 3

    def state():
        with h.connections() as c:
            return c.execute("""
                SELECT r.output_sha256,r.finished_at,e.lease_expires_at-now()
                FROM agent_runtime.step_receipts r JOIN agent_runtime.executions e USING(execution_id)
                WHERE r.execution_id=%s AND r.action_name='aggregate_dataset_revision'
            """, (task,)).fetchone()
    first = state()
    if first[2]:
        time.sleep(max(0, first[2].total_seconds()) + .15)
    with patch.object(AuthorizedDatasetAnalysisRuntime, "aggregate",
                      side_effect=AssertionError("replay")) as aggregate:
        client.call(path + "/resume", {})
        client.complete(path)
        aggregate.assert_not_called()
    assert first[:2] == state()[:2]


def fault(h, client, fmt, name, denied):
    rows = data["sample"](0)
    pid = client.call("/product-api/v2/projects", {
        "contract_version": "create-private-project-v2", "name": "Regional review",
    }, expected=(201,))["project_id"]
    principal = h.app.state.auth_service.require_principal(client.cookie.split("=", 1)[1])[0]
    base = client.upload(pid, rows, fmt)
    rev = base.split("/")[-2]

    def monthly():
        task = client.call(base, {"question": "销售额环比"})["task_id"]
        return task, client.complete(base + "/" + task)

    parent, report = monthly()
    root = base + "/" + parent + "/regions"
    body = {"question": data["CASES"][0][0]}
    key = str(uuid4())
    counts(h, 1)
    for text in ("哪个地区拖累了利润", "哪个地区拖累了销售，为什么", "去掉东区后哪个地区拖累了销售"):
        assert client.call(root, {"question": text})["status"] == "unsupported"
    counts(h, 1)
    if name == "race":
        barrier = threading.Barrier(2)

        def submit(_):
            barrier.wait(10)
            return client.call(root, body, key=key)["task_id"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            task, other = pool.map(submit, range(2))
        assert task == other
    elif name == "exit":
        with patch.object(RegionalBrief, "run", return_value=None):
            task = client.call(root, body, key=key)["task_id"]
        recover(h, principal, pid, rev, parent, task, root + "/" + task, client)
    else:
        task = client.call(root, body, key=key)["task_id"]
    child = client.complete(root + "/" + task)
    assert child["parent_id"] == parent and child["revision_id"] == rev
    assert child["parent_receipts"] == report["receipts"]
    assert child["normalized"] == report["normalized"]
    check_report(child, rows)
    assert client.call(root)["task_id"] == task
    counts(h, 2)
    if name == "exit":
        return
    if name == "revision":
        root = root.replace(base, client.upload(pid, data["sample"](1), fmt))
    elif name in ("parent", "race"):
        second, _ = monthly()
        assert parent != second
        root = root.replace(parent, second)
        assert client.call(root)["task_id"] is None
        if name == "race":
            client.call(root, body, key=key, expected=(409,))
            counts(h, 3)
            return
    elif name == "partial":
        denied.add(next(iter(data["CASES"][0][1])))
    elif name == "revoked":
        h.app.state.product_dataset_service._authorization.revoke_project(principal, UUID(pid))
    elif name in ("parent_hash", "child_hash"):
        with h.connections() as c, c.transaction():
            assert c.execute("""
                UPDATE agent_runtime.step_receipts SET input_sha256=%s
                WHERE execution_id=%s AND action_name='aggregate_dataset_revision'
            """, ("0"*64, parent if name == "parent_hash" else task)).rowcount == 1
    else:
        raise AssertionError(name)
    path = root + "/" + task
    probes = [(path, None), (path + "/resume", {})]
    if name != "parent":
        probes.append((root, None))
    if name not in ("child_hash", "parent"):
        probes.append((root, body))
    for url, payload in probes:
        reply = client.call(url, payload, expected=(403, 404, 409))
        assert set(reply) == {"detail"} and set(reply["detail"]) <= {"message", "code"}
        assert not any(v in str(reply) for v in ("岭南", "西北", "715", "720"))
    counts(h, 3 if name == "parent" else 2)

def chrome(rows, fmt, question, missing):
    with tempfile.TemporaryDirectory(prefix="regions-chrome-") as folder:
        filename = "sales." + fmt
        (Path(folder) / filename).write_bytes(data["encode"](rows, fmt))
        (Path(folder) / ("other." + fmt)).write_bytes(data["encode"](data["sample"](2), fmt))
        proc = subprocess.run(
            ["node", "scripts/monthly_brief_browser.cjs", folder, "regions"],
            input=json.dumps(dict(file=filename, pwd=PASSWORD, question=question,
                                  missing=missing)) + "\n",
            text=True, stdout=subprocess.PIPE, timeout=123,
        )
        assert proc.returncode == 0, proc.returncode
        return json.loads(proc.stdout)


def browser(h, fmt, case):
    rows = data["sample"](case)
    missing = "region" not in rows[0]
    snapshot = chrome(rows, fmt, data["CASES"][case][0], missing)
    oracle = data["oracle"](rows)
    assert snapshot["fits"]
    assert snapshot["totals"] == [list(pair) for pair in zip(
        oracle["months"], oracle["amounts"], strict=True)]
    assert snapshot["delta"] == oracle["delta"] and snapshot["currency"] == oracle["currency"]
    counts(h, 1 if missing else 2)
    if missing:
        assert "没有地区列" in snapshot["status"] and "task" not in snapshot and "rows" not in snapshot
        return
    assert snapshot["reopened"] and snapshot["cleared"]
    assert snapshot["headers"][1:3] == oracle["months"]
    assert "不能推断因果" in snapshot["limit"]
    actual = []
    for name, a, b, change, lines in snapshot["rows"]:
        x, y = map(int, lines.split(" / "))
        actual.append([name, a, b, change, x, y])
    finding = snapshot["finding"]
    leaders = oracle["leaders"]
    if leaders:
        for name, *_ in oracle["rows"]:
            assert (name in finding) == (name in leaders)
        assert ("并列" in finding) == (len(leaders) > 1)
        assert "负贡献最大" in finding and oracle["rows"][0][3] in finding
    else:
        assert "没有地区产生负贡献" in finding
    diff = Decimal(snapshot["delta"])
    assert ("上升" if diff > 0 else "下降" if diff < 0 else "持平") in finding
    assert snapshot["equation"].endswith(" USD")
    check_report(dict(oracle, rows=actual, equation=snapshot["equation"][:-4]), rows)
    assert snapshot["parent"] != snapshot["task"]
    with h.connections() as c:
        for task in (snapshot["parent"], snapshot["task"]):
            hashes = c.execute("""
                SELECT r.output_sha256, e.plan_json->'binding'->>'dataset_revision_id',
                       e.plan_json->>'normalized_sha256'
                  FROM agent_runtime.step_receipts r
                  JOIN agent_runtime.executions e USING(execution_id)
                  JOIN product_auth.project_task_bindings b USING(execution_id)
                 WHERE e.execution_id=%s AND e.status='completed' AND b.state='active'
            """, (task,)).fetchall()
            assert len(hashes) == 2 and task in snapshot["proof"]
            for digest, revision, normalized in hashes:
                assert revision == snapshot["revision"]
                assert all(x in snapshot["proof"] for x in (digest, revision, normalized))
                if task == snapshot["parent"]:
                    assert digest in snapshot["parentProof"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("db", "chrome"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__ or data["manifest"]() != json.loads((ROOT / "manifest.json").read_text()):
        raise RuntimeError("assertions and frozen files required")
    cases = data["SAFETY"] if args.suite == "db" else range(len(data["CASES"]))
    failures = 0
    with args.output.open("x", encoding="utf8") as log:
        for fmt in ("csv", "xlsx"):
            for case in cases:
                start = time.monotonic()
                result = dict(fmt=fmt, case=case, passed=False)
                try:
                    denied = set()
                    with disposable(lambda user, ctx, name: name not in denied) as h, live(h):
                        client = Client(h)
                        if args.suite == "db":
                            fault(h, client, fmt, case, denied)
                        else:
                            browser(h, fmt, case)
                        result.update(observe(h))
                    assert time.monotonic() - start <= 120
                    result["passed"] = True
                except Exception as exc:
                    failures += 1
                    result["error"] = type(exc).__name__
                    traceback.print_exc()
                result["seconds"] = round(time.monotonic() - start, 3)
                print(json.dumps(result), file=log, flush=True)
                print(fmt, case, result["passed"], result["seconds"], flush=True)
    raise SystemExit(bool(failures))


if __name__ == "__main__":
    main()
