"""L1. Never accepts an existing project, database name or blob path."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import tempfile
import time
import traceback
from unittest.mock import patch
from uuid import UUID, uuid4

# Parser subprocesses import the entry module under spawn. Keep unrelated
# database, web and driver setup out of their resource envelope.
@contextmanager
def seeded(fmt, trace=None):
    from scripts.verify_history import create, project
    from scripts.verify_regions import Client, check_report, counts, data, disposable, live
    from scripts.upload_observer import upload
    from contextlib import nullcontext

    def observe(i):
        return nullcontext() if trace is None else upload(trace,i)

    with disposable(retention=True) as h, live(h):
        owner = Client(h)
        other = Client(h, "other@example.com")
        pid = project(owner, "Retention")
        rows = data["sample"](0)
        key = str(uuid4())
        original = owner.call
        with observe(1), patch.object(owner, "call", side_effect=lambda *a, **kw: original(*a, **kw, key=key)) as call:
            base = owner.upload(pid, rows, fmt)
            replay = call.call_args
        parent = create(owner, base, "销售额环比")
        regions = base + "/" + parent + "/regions"
        child = create(owner, regions, data["CASES"][0][0])
        check_report(owner.complete(regions + "/" + child), rows)
        with observe(2):
            second = owner.upload(pid, data["sample"](1), fmt)
        assert base != second
        counts(h, 2)
        yield h, owner, other, dict(fmt=fmt, pid=pid, revision=base.split("/")[-2],
                                    parent=parent, child=child, second=second.split("/")[-2]), replay, key


def interrupt(database, storage, operation):
    import psycopg
    from backend.datasets.lifecycle import PrivateDatasetLifecycleService
    from backend.datasets.lifecycle_models import DatasetLifecycleSettings
    from backend.datasets.private_storage import PrivateLocalBlobStore
    service = PrivateDatasetLifecycleService(
        lambda: psycopg.connect(**database, autocommit=True),
        PrivateLocalBlobStore(Path(storage)), settings=DatasetLifecycleSettings(enabled=True, lease_seconds=4),
        after_first_blob_delete=lambda: os._exit(73),
    )
    service.resume_deletion(operation, trusted_local=True)


def database(fmt, steps, trace=None):
    from backend.datasets.persistence_models import PersistenceFailure
    from scripts.verify_history import project
    from scripts.verify_regions import counts, data
    from scripts.verify_views import snapshot
    with seeded(fmt, trace) as (h, owner, other, case, replay, key):
        pid, rev = case["pid"], case["revision"]
        home = "/product-api/v2/projects/" + pid
        datasets = home + "/datasets"
        version = datasets + "/" + rev
        root = version + "/briefs"
        parent = root + "/" + case["parent"]
        regions = parent + "/regions"
        child = regions + "/" + case["child"]
        status = home + "/retention"
        path = status + "/" + rev
        other_pid = project(owner, "Control")
        control = owner.upload(other_pid, data["sample"](0), fmt).removesuffix("/briefs")
        sibling = datasets + "/" + case["second"]
        service = h.app.state.retention
        before = snapshot(h)

        def sql(statement, *args):
            with h.connections() as c:
                return c.execute(statement, args).fetchall()

        def files(r):
            row = sql("""SELECT a.revision_id,a.storage_ref,d.storage_ref
                FROM dataset_store.asset_revisions a JOIN dataset_store.dataset_revisions d
                ON (a.project_id,a.revision_id)=(d.project_id,d.asset_revision_id)
                WHERE d.dataset_revision_id=%s""", r)[0]
            return row[0], *(service._blobs._path(x) for x in row[1:])

        def quota():
            return sql("SELECT used_bytes FROM dataset_store.projects WHERE project_id=%s", pid)[0][0]

        def bindings():
            return sql("SELECT state FROM product_auth.project_task_bindings WHERE project_id=%s", pid)

        def owners():
            return sql("SELECT project_id,owner_user_id,state FROM product_auth.project_owners ORDER BY 1")

        def audit(event):
            return sql("""SELECT count(*) FROM dataset_store.lifecycle_audit_events
                WHERE asset_revision_id=%s AND event_type=%s""", asset, event)[0][0]

        def body(action):
            return dict(action=action, confirm_revision=rev)

        def change(action):
            return owner.call(path, body(action))["items"][0]["state"]

        def deny():
            assert [r["dataset_revision_id"] for r in owner.call(datasets)["revisions"]] == [case["second"]]
            for url in (version, version + "/preview", root, parent, regions, child,
                        root + "/history", regions + "/history"):
                error = owner.call(url, expected=(404,))
                assert not any(x in str(error) for x in (rev, case["parent"], case["child"], "岭南"))
            for url in (root, regions):
                owner.call(url, {"question": "销售额环比"}, expected=(404,))
            for url in (parent, child):
                owner.call(url + "/resume", {}, expected=(404,))
            counts(h, 2)
            assert before == snapshot(h)

        asset, raw, normalized = files(rev)
        controls = {p: p.read_bytes() for url in (sibling, control)
                    for p in files(url.split("/")[-1])[1:]}
        initial, ownership = quota(), owners()
        size = raw.stat().st_size + normalized.stat().st_size
        assert len(controls) == 4 and initial > size > 0 and len(before) == 4
        assert bindings() == [("active",)] * 2 and owner.call(status) == {"items": []}
        steps.append(1)
        owner.call(path, body("delete"), headers={"X-CSRF-Token": ""}, expected=(403,))
        other.call(status, expected=(404,))
        other.call(path, body("delete"), expected=(404,))
        owner.call(path.replace(pid, other_pid), body("delete"), expected=(404,))
        owner.call(path, dict(body("expire"), confirm_revision=case["second"]), expected=(404,))
        owner.call(path, body("retry"), expected=(404,))
        owner.call(path, body("purge"), expected=(422,))
        assert owner.call(version)["state"] == "ready" and quota() == initial and not owner.call(status)["items"]
        steps.append(2)
        service.set_retention(UUID(pid), asset, datetime.now(timezone.utc)-timedelta(seconds=1),
                              trusted_local=True)
        deny()
        assert owner.call(status)["items"][0]["state"] == "expired"
        assert change("expire") == change("expire") == "expired"
        assert audit("revision_expired") == 1 and quota() == initial
        steps.append(3)
        deny()
        assert bindings() == [("revoked",)] * 2
        steps.append(4)
        with patch.object(service._blobs, "remove", side_effect=PersistenceFailure("injected")):
            assert change("delete") == "deleting"
        assert quota() == initial and raw.exists() and normalized.exists()
        assert owner.call(status)["items"][0]["state"] == "deleting"
        deny()
        steps.append(5)
        op = sql("SELECT operation_id FROM dataset_store.lifecycle_operations")[0][0]
        proc = multiprocessing.get_context("spawn").Process(
            target=interrupt, args=(h.database, h.app.state.product_dataset_service._settings.storage_root, op))
        proc.start()
        proc.join(20)
        assert proc.exitcode == 73 and not raw.exists() and normalized.exists()
        assert change("retry") == "deleting" and quota() == initial
        remaining = sql("""SELECT extract(epoch FROM lease_expires_at-clock_timestamp())
            FROM dataset_store.lifecycle_operations WHERE operation_id=%s""", op)[0][0]
        assert remaining > 0 and normalized.exists()
        time.sleep(float(remaining) + .1)
        steps.append(6)
        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(change, ("retry", "retry"))) == ["deleted", "deleted"]
        assert change("delete") == "deleted" and not normalized.exists() and not raw.exists()
        assert quota() == initial - size and audit("deletion_completed") == 1
        assert sql("""SELECT state,logical_bytes,quota_released_bytes,attempt_count
                   FROM dataset_store.lifecycle_operations""") == [("completed", size, size, 3)]
        deny()
        steps.append(7)
        owner.call(*replay.args, **dict(replay.kwargs, key=key, expected=(404, 409)))
        assert owners() == ownership and quota() == initial - size
        assert all(p.read_bytes() == content for p, content in controls.items())
        for url in (sibling, control):
            assert owner.call(url)["state"] == "ready" and owner.call(url + "/preview")
        deny()
        steps.append(8)


def chrome(fmt, steps, trace=None):
    from backend.datasets.persistence_models import PersistenceFailure
    from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
    from scripts.monthly_diagnostics import read_frame
    from scripts.verify_regions import counts, PASSWORD
    from scripts.verify_views import snapshot
    with seeded(fmt, trace) as (h, _, _, case, _, _):
        before = snapshot(h)
        case["hashes"] = [r[3] for r in before]
        assert len(case["hashes"]) == 4
        blobs = h.app.state.retention._blobs
        remove = blobs.remove
        calls = []

        def fail_once(ref):
            calls.append(ref)
            if len(calls) == 1:
                raise PersistenceFailure("injected")
            remove(ref)

        with patch.object(AuthorizedDatasetAnalysisRuntime, "aggregate",
                          side_effect=AssertionError("unexpected aggregate")) as aggregate, \
                patch.object(blobs, "remove", side_effect=fail_once), \
                tempfile.TemporaryDirectory() as folder, subprocess.Popen(
                    ["node", "scripts/monthly_brief_browser.cjs", folder, "retention"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            try:
                print(json.dumps(dict(pwd=PASSWORD, retention=case)), file=proc.stdin, flush=True)
                for step in range(1, 9):
                    assert read_frame(proc.stdout) == {"step": step}
                    if step == 8:
                        assert proc.wait(timeout=10) == 0
                        aggregate.assert_not_called()
                        assert before == snapshot(h)
                        counts(h, 2)
                        assert len(calls) == 3 and len(set(calls)) == 2
                        with h.connections() as c:
                            assert c.execute("""SELECT state,logical_bytes=quota_released_bytes
                                FROM dataset_store.lifecycle_operations""").fetchall() == [("completed", True)]
                    steps.append(step)
            finally:
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("database", "chrome"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    total = 0
    with args.output.open("x") as log:
        for fmt in ("csv", "xlsx"):
            trace = {}
            steps = []
            error = None
            started = time.monotonic()
            try:
                (database if args.suite == "database" else chrome)(fmt, steps, trace)
                assert steps == list(range(1, 9)) and time.monotonic() - started <= 300
            except Exception as exc:
                traceback.print_exc()
                error = type(exc).__name__
                if len(steps) == 8:
                    steps.pop()
            total += len(steps)
            result = dict(fmt=fmt, passed=steps, **trace, error=error, seconds=round(time.monotonic()-started, 3))
            print(json.dumps(result), file=log, flush=True)
            print(result, flush=True)
    raise SystemExit(int(total != 16))


if __name__ == "__main__":
    main()
