"""H1 synthetic history journeys. Never use a running instance or existing profile."""

import argparse
from contextlib import contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import tempfile
import time
import traceback
from unittest.mock import patch
from uuid import UUID

from backend.product_facade.brief import BriefService
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
from scripts.monthly_diagnostics import read_frame
from scripts.verify_regions import Client, counts, data, disposable, live, PASSWORD


def create(client, root, question):
    task = client.call(root, {"question": question})["task_id"]
    client.complete(root + "/" + task)
    return task


def project(client, name):
    return client.call("/product-api/v2/projects", {
        "contract_version": "create-private-project-v2", "name": name,
    }, expected=(201,))["project_id"]


@contextmanager
def seed(fmt):
    blocked = set()
    with disposable(lambda user, ctx, name: name not in blocked) as h, live(h):
        owner = Client(h)
        other = Client(h, "other@example.com")
        pid = project(owner, "History test")
        root = owner.upload(pid, data["sample"](0), fmt)
        parents = [create(owner, root, "销售额环比") for _ in range(4)]
        children = [create(owner, root + "/" + p + "/regions", data["CASES"][0][0])
                    for p in (parents[0], parents[0], parents[-1])]
        second = owner.upload(pid, data["sample"](1), fmt)
        assert root != second
        counts(h, 7)
        principal = h.app.state.auth_service.require_principal(owner.cookie.split("=", 1)[1])[0]

        def revoke():
            h.app.state.product_dataset_service._authorization.revoke_project(principal, UUID(pid))

        yield h, owner, other, pid, root, second, parents, children, blocked, revoke


def database(fmt, passed):
    with seed(fmt) as (h, owner, other, pid, root, second, parents, children, blocked, revoke):
        first, last = parents[0], parents[-1]
        regions = root + "/" + first + "/regions"
        latest = root + "/" + last + "/regions"
        child = regions + "/" + children[0]
        a, b = root + "/history", regions + "/history"

        def page(url, expected, more=False):
            result = owner.call(url)
            assert set(result) == {"project_id", "revision_id", "parent_id", "items", "next_before"}
            assert result["project_id"] == pid
            assert result["revision_id"] == url.split("/datasets/")[1].split("/")[0]
            parent = url.split("/regions/")[0].split("/")[-1] if "/regions/" in url else None
            assert result["parent_id"] == parent
            assert [item["task_id"] for item in result["items"]] == expected
            assert all(set(item) == {"created_at", "task_id"} for item in result["items"])
            assert result["next_before"] == (expected[-1] if more else None)

        def deny(*paths, client=owner):
            for url in paths:
                result = client.call(url, expected=(401, 403, 404, 409))
                assert not any(key in result for key in ("items", "report", "task_id"))
                assert not any(value in str(result) for value in (*parents, *children, "岭南"))

        assert owner.call(root)["task_id"] == last
        page(a, parents[::-1][:3], True)
        page(a + "?before=" + parents[1], [first])
        with h.connections() as conn, conn.transaction():
            conn.execute("""UPDATE agent_runtime.executions
                SET created_at=(SELECT min(created_at) FROM agent_runtime.executions)""")
        ordered = sorted(parents, reverse=True)
        with patch.object(BriefService, "run", return_value=None):
            pending = owner.call(root, {"question": "销售额环比"})["task_id"]
        page(a, ordered[:3], True)
        page(a + "?before=" + ordered[2], ordered[3:])
        deny(a + "?before=" + pending)
        passed.append(1)
        page(b, sorted(children[:2], reverse=True))
        page(latest + "/history", [children[-1]])
        deny(latest + "/" + children[0], latest + "/history?before=" + children[0],
             a + "?before=" + children[0], b + "?before=" + last)
        passed.append(2)
        page(second + "/history", [])
        other_pid = project(owner, "Other project")
        deny(second + "/" + first, second + "/history?before=" + last,
             a.replace(pid, other_pid), b.replace(pid, other_pid))
        passed.append(3)
        deny(a, b, child, client=other)
        # A rejected anonymous request has no registration cookie to capture.
        for url in (a, b, child):
            conn = HTTPConnection("127.0.0.1", 8796, timeout=20)
            try:
                conn.request("GET", url)
                reply = conn.getresponse()
                assert reply.status in (401, 403, 404, 409)
                payload = json.loads(reply.read())
                assert not any(key in payload for key in ("items", "report", "task_id"))
                assert not any(value in str(payload) for value in (*parents, *children, "岭南"))
            finally:
                conn.close()
        passed.append(4)

        def snapshot():
            with h.connections() as conn:
                return conn.execute("""SELECT e.execution_id,e.state_version,r.step_id,
                    r.output_sha256,r.finished_at FROM agent_runtime.executions e
                    LEFT JOIN agent_runtime.step_receipts r USING(execution_id) ORDER BY 1,3""").fetchall()

        before = snapshot()
        with patch.object(AuthorizedDatasetAnalysisRuntime, "aggregate",
                          side_effect=AssertionError("replay")) as tool:
            for _ in range(2):
                page(a, ordered[:3], True)
                page(b, sorted(children[:2], reverse=True))
                assert owner.call(child)["report"]["parent_id"] == first
            tool.assert_not_called()
        assert snapshot() == before and len(before) == 15
        passed.append(5)
        blocked.add("岭南")
        deny(b, child)
        blocked.clear()
        passed.append(6)

        def corrupt(task):
            with h.connections() as conn, conn.transaction():
                assert conn.execute("""UPDATE agent_runtime.step_receipts SET input_sha256=%s
                    WHERE execution_id=%s AND action_name='aggregate_dataset_revision'""",
                    ("0"*64, task)).rowcount == 1

        corrupt(children[0])
        deny(b, child)
        corrupt(last)
        deny(latest + "/history", root + "/" + last,
             a if last in ordered[:3] else a + "?before=" + ordered[2])
        passed.append(7)
        revoke()
        deny(a, b, regions, child, second + "/history")
        assert snapshot() == before
        passed.append(8)


def chrome(fmt, passed):
    with seed(fmt) as (h, _, _, pid, root, second, parents, children, _, revoke):
        with h.connections() as conn:
            hashes = [row[0] for row in conn.execute("""
                SELECT output_sha256 FROM agent_runtime.step_receipts
                WHERE execution_id IN (%s,%s)""", (parents[0], children[0]))]
        assert len(hashes) == 4
        history = dict(pid=pid, revision=root.split("/")[-2], second=second.split("/")[-2],
                       parents=parents, children=children, hashes=hashes, fmt=fmt,
                       expected=data["oracle"](data["sample"](0)))
        with tempfile.TemporaryDirectory() as folder, subprocess.Popen(
            ["node", "scripts/monthly_brief_browser.cjs", folder, "history"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        ) as proc:
            try:
                print(json.dumps(dict(pwd=PASSWORD, history=history)), file=proc.stdin, flush=True)
                for step in range(1, 9):
                    assert read_frame(proc.stdout) == {"step": step}
                    if step == 7:
                        revoke()
                        print("revoked", file=proc.stdin, flush=True)
                    if step == 8:
                        assert proc.wait(timeout=10) == 0
                        counts(h, 7)
                    passed.append(step)
            finally:
                if proc.poll() is None:
                    proc.terminate()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("db", "chrome"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    total = 0
    with args.output.open("x") as log:
        for fmt in ("csv", "xlsx"):
            passed = []
            start = time.monotonic()
            error = None
            try:
                (chrome if args.suite == "chrome" else database)(fmt, passed)
                assert time.monotonic() - start <= 240
            except Exception as exc:
                traceback.print_exc()
                error = type(exc).__name__
                if len(passed) == 8:
                    passed.pop()
            total += len(passed)
            result = dict(fmt=fmt, suite=args.suite, passed=passed, error=error,
                          seconds=round(time.monotonic()-start, 3))
            print(json.dumps(result), file=log, flush=True)
            print(result, flush=True)
    raise SystemExit(int(total != 16))


if __name__ == "__main__":
    main()
