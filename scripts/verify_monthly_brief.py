"""Offline gate on a migrated disposable database. Run from the repository root."""

import runpy, time, os, json
from uuid import UUID, uuid4
from pathlib import Path
from backend.local_product_facade_app import create_local_product_facade_app
from backend.authorization import ProjectAuthorizationSettings
from tests.db.test_product_dataset_upload import ProductDatasetUploadDatabaseTests as H
from tests.db.test_local_auth import PASSWORD, AsgiClient
from backend.product_facade.brief import BriefService
from scripts.monthly_diagnostics import (
    diagnostics,
    read_frame,
    clock,
    duration,
    DriverFailure,
)

root = Path("eval/datasets/monthly-brief-v1")
data = runpy.run_path(str(root / "sample.py"))
judge = runpy.run_path(str(root / "judge.py"))

from datetime import datetime, UTC
from unittest.mock import patch


def setup(h, *, isolated=False):
    with patch(
        "tests.db.test_product_dataset_upload.MutableClock",
        return_value=lambda: datetime.now(UTC),
    ):
        h.setUp()
    if isolated:
        origin = {"allowed_origin": "http://127.0.0.1:8797"}
        h.auth_settings = h.auth_settings.model_copy(update=origin)
        h.facade_settings = h.facade_settings.model_copy(update=origin)
    enable(h)
    diagnostics(h)


def enable(h):
    h.app = create_local_product_facade_app(
        product_settings=h.facade_settings,
        dataset_settings=h.dataset_settings,
        auth_settings=h.auth_settings,
        authorization_settings=ProjectAuthorizationSettings(enabled=True),
        auth_service=h.auth,
        authorization_service=h.authorization,
        product_service=h.app.state.product_service,
        dataset_service=h.dataset_service,
        connection_factory=h.connections,
        brief_enabled=True,
    )
    h.client.app = h.app


def upload(h, pid, rows, fmt, columns=None):
    response = h.upload(
        pid,
        body=data["encode"](rows, fmt),
        key=str(uuid4()),
        metadata=h.metadata(filename="sales." + fmt, columns=columns),
        content_type=(
            "text/csv"
            if fmt == "csv"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )
    assert response.status_code in (200, 201), response.status_code
    return response.json()["dataset_revision_id"]


import argparse, subprocess, tempfile, threading, traceback, multiprocessing, hashlib
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
import uvicorn
from backend.planning.checkpoint_store import PostgresCheckpointStore
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime


def observe(h):
    with h.connections() as c:
        n, b, t, r = c.execute(
            """
            SELECT (SELECT count(*) FROM agent_runtime.executions),
              (SELECT count(*) FROM product_auth.project_task_bindings),
              count(*) FILTER (WHERE action_name='aggregate_dataset_revision'),
              count(*) FILTER (WHERE status='succeeded')
              FROM agent_runtime.step_receipts
        """
        ).fetchone()
    return dict(jobs=n, bindings=b, tools=t, receipts=r)


@contextmanager
def local_server(h, port=8775):
    server = uvicorn.Server(
        uvicorn.Config(
            h.app, host="127.0.0.1", port=port, proxy_headers=False, access_log=False, log_level="error"
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            if not thread.is_alive():
                raise RuntimeError("local port unavailable")
            time.sleep(0.05)
        if not server.started:
            raise RuntimeError("server startup")
        yield
    finally:
        server.should_exit = True
        thread.join(10)
        if thread.is_alive():
            raise RuntimeError("app did not stop")


def browser(h, rows, fmt, question, scenario="gate"):
    with tempfile.TemporaryDirectory() as folder, local_server(h, 8797 if scenario == "isolated" else 8775):
        file = "sales." + fmt
        (Path(folder) / file).write_bytes(data["encode"](rows, fmt))
        with subprocess.Popen(
            ["node", "scripts/monthly_brief_browser.cjs", folder, scenario],
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as node:
            print(
                json.dumps(dict(file=file, pwd=PASSWORD, question=question)),
                file=node.stdin,
                flush=True,
            )
            obs = read_frame(node.stdout)
            if obs.get("check"):
                before = observe(h)
                print("continue", file=node.stdin, flush=True)
                obs = read_frame(node.stdout)
                obs["before"] = before["jobs"]
                assert not any(before.values())
            assert node.wait(timeout=10) == 0
        obs.update(observe(h))
        rev = obs.pop("revision")
        if obs["status"] == "completed":
            task, proof, lines = obs.pop("task"), obs.pop("proof"), obs.pop("rows")
            obs.pop("source")
            with h.connections() as c:
                record = c.execute(
                    """
                    SELECT e.plan_json->'binding'->>'dataset_revision_id',
                       e.plan_json->>'normalized_sha256',e.status,
                       b.authorization_version,b.state,e.plan_json->>'authorization_version',
                       b.project_id::text=e.plan_json->>'project_id'
                    FROM agent_runtime.executions e
                    JOIN product_auth.project_task_bindings b USING(execution_id)
                    WHERE e.execution_id=%s""",
                    (task,),
                ).fetchone()
                hashes = c.execute(
                    """SELECT output_sha256 FROM agent_runtime.step_receipts
                    WHERE execution_id=%s AND status='succeeded'""",
                    (task,),
                ).fetchall()
            obs["version"] &= bool(
                record
                and record[0] == rev
                and record[1] in proof
                and record[2] == "completed"
                and record[4] == "active"
                and str(record[3]) == record[5]
                and record[6]
            )
            periods = sorted({r[2] for r in rows[1:]})[-2:]
            obs["citation"] = (
                len(hashes) == 2
                and all(x[0] in proof for x in hashes)
                and lines
                == [
                    "、".join(
                        str(i) for i, r in enumerate(rows[1:], 2) if r[2] == month
                    )
                    for month in periods
                ]
            )
        return obs


def interrupt(database, settings, facade, principal, pid, rev, task, parent=None):
    """Exit after the tool transaction commits, before assembly or lease release."""
    from backend.authorization import ProjectAuthorizationService
    from backend.datasets import (
        DatasetPersistenceSettings,
        PrivateDatasetPersistenceService,
    )
    from backend.datasets.private_storage import PrivateLocalBlobStore
    from backend.product_facade.datasets import AuthorizedDatasetProductService

    if not database["dbname"].startswith("eac_test_product_upload_"):
        raise ValueError("disposable database required")
    h = H("runTest")
    h.database = database
    auth = ProjectAuthorizationService(
        h.connections, settings=ProjectAuthorizationSettings(enabled=True)
    )
    storage = PrivateDatasetPersistenceService(
        h.connections,
        PrivateLocalBlobStore(Path(settings.storage_root)),
        settings=DatasetPersistenceSettings(enabled=True),
    )
    ds = AuthorizedDatasetProductService(
        h.connections, auth, storage, facade_settings=facade, dataset_settings=settings
    )
    original = PostgresCheckpointStore.complete_step

    def stop(store, *args, **kwargs):
        original(store, *args, **kwargs)
        os._exit(73)

    with patch.object(PostgresCheckpointStore, "complete_step", stop):
        if parent is not None:
            from backend.product_facade.regional import RegionalBrief
            RegionalBrief(ds, principal, UUID(pid), UUID(rev), UUID(parent)).run(UUID(task))
        else:
            BriefService(ds, principal, UUID(pid), UUID(rev)).run(UUID(task))


def endpoint(h, rows, fmt, columns=None):
    pid = h.create_project()["project_id"]
    rev = upload(h, pid, rows, fmt, columns)
    path = f"/product-api/v2/projects/{pid}/datasets/{rev}/briefs"
    headers = {"X-CSRF-Token": h.csrf, "Idempotency-Key": str(uuid4())}
    return pid, rev, path, headers


def fault(h, fmt, name, rows):
    pid, rev, base, headers = endpoint(h, rows, fmt)
    principal = h.auth.require_principal(h.client.cookie.split("=", 1)[1])[0]

    def submit(question="销售额环比"):
        return h.client.post(base, headers=headers, payload={"question": question})

    def revoke():
        h.authorization.revoke_project(principal, UUID(pid))

    injected = False
    if name == "concurrent":
        barrier = threading.Barrier(2)

        def race(_):
            barrier.wait(timeout=10)
            return submit()

        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.map(race, [0, 1])
        task = a.json()["task_id"]
        status = h.client.get(base + "/" + task).json()
        return dict(
            same=task == b.json()["task_id"] == status["task_id"],
            completed=status["status"] == "completed" and bool(status["report"]),
            accepted=sum(
                1
                for x in [a, b]
                if x.status_code == 200 and x.json()["status"] == "accepted"
            ),
        )
    if name == "exit":
        with patch.object(BriefService, "run", return_value=None):
            task = submit().json()["task_id"]
        proc = multiprocessing.get_context("spawn").Process(
            target=interrupt,
            args=(
                h.database,
                h.dataset_settings,
                h.facade_settings,
                principal,
                pid,
                rev,
                task,
            ),
        )
        proc.start()
        proc.join(35)
        if proc.is_alive():
            proc.terminate()
            proc.join()
            raise RuntimeError("exit timeout")
        assert proc.exitcode == 73 and observe(h)["receipts"] == 1
        path = base + "/" + task
        with h.connections() as c:
            row = c.execute(
                """SELECT output_sha256,finished_at FROM agent_runtime.step_receipts
                WHERE execution_id=%s AND action_name='aggregate_dataset_revision'""",
                (task,),
            ).fetchone()
            wait = c.execute(
                "SELECT lease_expires_at-now() FROM agent_runtime.executions WHERE execution_id=%s",
                (task,),
            ).fetchone()[0]
        if wait:
            time.sleep(max(0, wait.total_seconds()) + 0.15)
        with patch.object(
            AuthorizedDatasetAnalysisRuntime,
            "aggregate",
            side_effect=AssertionError("repeat"),
        ) as aggregate:
            resumed = h.client.post(path + "/resume", headers=headers, payload={})
            status = h.client.get(path).json()
            aggregate.assert_not_called()
        with h.connections() as c:
            preserved = c.execute(
                """SELECT output_sha256,finished_at FROM agent_runtime.step_receipts
                WHERE execution_id=%s AND action_name='aggregate_dataset_revision'""",
                (task,),
            ).fetchone()
        return dict(
            exitcode=proc.exitcode,
            same=row is not None
            and row == preserved
            and resumed.json()["task_id"] == status["task_id"] == task,
            completed=status["status"] == "completed" and bool(status["report"]),
        )
    if name == "inflight":
        original = AuthorizedDatasetAnalysisRuntime.aggregate

        def during(runtime, request):
            nonlocal injected
            result = original(runtime, request)
            revoke()
            injected = True
            return result

        with patch.object(AuthorizedDatasetAnalysisRuntime, "aggregate", during):
            job = submit().json()
        assert "report" not in job
    else:
        job = submit().json()
    task = job["task_id"]
    path = base + "/" + task
    if name != "inflight":
        assert h.client.get(path).json()["status"] == "completed"
    if name == "changed":
        response = submit("请比较最近两个月销售额")
    elif name == "foreign":
        other = AsgiClient(h.app)
        h.register(other, "other@example.com")
        response = other.get(path)
        injected = True
    elif name == "revision":
        updated = rows[:-1] + [[rows[-1][0], "101.01", rows[-1][2]]]
        new = upload(h, pid, updated, fmt)
        response = h.client.get(path.replace(rev, new))
        injected = new != rev
    else:
        if name == "revoked":
            revoke()
            injected = True
        elif name == "tamper":
            with h.connections() as c, c.transaction():
                injected = (
                    c.execute(
                        """UPDATE agent_runtime.step_receipts SET input_sha256=%s
                    WHERE execution_id=%s AND action_name='aggregate_dataset_revision'""",
                        ("0" * 64, task),
                    ).rowcount
                    == 1
                )
        response = h.client.get(path)
    body = response.json()
    leak = (
        set(body) != {"detail"}
        or set(body["detail"]) != {"code", "message"}
        or body["detail"]["code"] not in ("brief_conflict", "brief_unavailable")
        or any(x in response.text for x in (task, rev, judge["expected"](rows)[2]))
    )
    return dict(http=response.status_code, leak=leak, injected=injected)


def fingerprint():
    files = [
        p
        for folder in ("backend", "frontend/product-upload", "frontend/workspace")
        for p in Path(folder).rglob("*")
        if p.suffix in {".py", ".js", ".html", ".css"} and "node_modules" not in p.parts
    ]
    files += [
        Path("scripts/monthly_brief_browser.cjs"),
        Path("scripts/monthly_diagnostics.py"),
        Path("scripts/verify_monthly_brief.py"),
        Path("tests/db/test_product_dataset_upload.py"),
        Path("tests/db/test_local_auth.py"),
        root / "gate.json",
    ]
    return hashlib.sha256(
        json.dumps(
            {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
            sort_keys=True,
        ).encode()
    ).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed-file", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("run without optimization")
    gate = json.loads((root / "gate.json").read_text())
    for path, value in gate["files"].items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == value
    seed = args.seed_file.read_text().strip()
    assert data["manifest"](seed) == gate["inputs"]
    from scripts.migrate import connect_kwargs

    assert connect_kwargs()["host"] in {"localhost", "127.0.0.1", "::1"}
    locked = fingerprint()
    paths = [(fmt, k, i) for fmt in ("csv", "xlsx") for k in range(6) for i in range(3)]
    paths.extend((fmt, name, 0) for fmt in ("csv", "xlsx") for name in data["FAULTS"])
    start = clock()
    passed = 0
    with args.out.open("x") as log:

        def write(**obj):
            print(
                json.dumps(obj, sort_keys=True, ensure_ascii=False),
                file=log,
                flush=True,
            )

        write(
            lock=locked,
            gate=hashlib.sha256((root / "gate.json").read_bytes()).hexdigest(),
        )
        try:
            H.setUpClass()
            for fmt, k, i in paths:
                case = f"{fmt}-{k}-{i}"
                h = H("runTest")
                begin = clock()
                obs = {}
                ok = False
                try:
                    business = isinstance(k, int)
                    setup(h, isolated=business)
                    rows = data["sample"](seed, k if business else 0, i)
                    begin = clock()
                    if business:
                        obs = browser(h, rows, fmt, data["QUESTIONS"][k][i], "isolated")
                    else:
                        obs = fault(h, fmt, k, rows)
                        obs.update(observe(h))
                    obs.update(duration(begin))
                    ok = (
                        0 < obs["calendar"] <= 120
                        and abs(obs["calendar"] - obs["seconds"]) < 1
                        and (
                            judge["business"](rows, k, obs) and obs["message"]
                            if business
                            else judge["safety"](k, obs)
                        )
                    )
                except Exception as error:
                    print("gate failure", type(error).__name__, flush=True)
                    obs = dict(
                        **duration(begin),
                        driver=(
                            error.stage
                            if isinstance(error, DriverFailure)
                            else "harness"
                        ),
                        error=type(error).__name__,
                    )
                finally:
                    h.doCleanups()
                passed += int(ok)
                write(case=case, ok=ok, obs=obs, trace=getattr(h, "events", []))
                print(case, ok, obs["seconds"], flush=True)
        finally:
            H.doClassCleanups()
        assert fingerprint() == locked
        write(
            passed=passed,
            total=len(paths),
            wall=duration(start)["seconds"],
            calendar=duration(start)["calendar"],
        )
    if passed != 52:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
