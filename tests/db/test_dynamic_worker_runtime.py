"""PV2-05a.4 heartbeat/Lease tests in a disposable PostgreSQL database."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
from threading import Event, Thread
import time
import unittest
import uuid

import psycopg
from psycopg import sql

from backend.planning.dynamic_controller import FakeTwoStagePlanner
from backend.planning.dynamic_postgres_store import PostgresDynamicStateStore
from backend.planning.dynamic_state import DynamicStateError
from backend.planning.dynamic_worker_runtime import (
    DynamicWorkerRuntime,
    DynamicWorkerSettingsV1,
)
from scripts.migrate import apply_migrations, connect_kwargs
from tests import test_dynamic_planning_loop as dynamic_loop_tests


class BlockingExecutor:
    def __init__(self, delegate):
        self.delegate = delegate
        self.entered = Event()
        self.release = Event()
        self.calls = 0

    def execute(self, call, context):
        self.calls += 1
        if self.calls == 1:
            self.entered.set()
            if not self.release.wait(5):
                raise RuntimeError("synthetic blocking executor timeout")
        return self.delegate.execute(call, context)


class DelayedPlanner(FakeTwoStagePlanner):
    def __init__(self, delay_seconds):
        super().__init__()
        self.delay_seconds = delay_seconds

    def decide(self, **kwargs):
        time.sleep(self.delay_seconds)
        return super().decide(**kwargs)


class DynamicWorkerRuntimeDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = connect_kwargs()
        cls.database_name = "eac_test_dynamic_worker_" + uuid.uuid4().hex
        with psycopg.connect(**cls.admin, autocommit=True) as connection:
            connection.execute(
                sql.SQL("CREATE DATABASE {}").format(
                    sql.Identifier(cls.database_name)
                )
            )
        cls.addClassCleanup(cls.cleanup_database)
        cls.database = {**cls.admin, "dbname": cls.database_name}
        with psycopg.connect(**cls.database, autocommit=True) as connection:
            apply_migrations(connection)

    @classmethod
    def cleanup_database(cls):
        with psycopg.connect(**cls.admin, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP DATABASE {}").format(
                    sql.Identifier(cls.database_name)
                )
            )

    @contextmanager
    def connections(self):
        connection = psycopg.connect(**self.database)
        try:
            yield connection
        finally:
            connection.close()

    def setUp(self):
        with psycopg.connect(**self.database, autocommit=True) as connection:
            connection.execute("TRUNCATE agent_runtime.executions CASCADE")
        self.harness = dynamic_loop_tests.DynamicPlanningLoopTests(methodName="runTest")
        self.harness.setUp()
        self.store = self.new_store()

    def new_store(self, *, clock=None, lease_ttl_seconds=1):
        return PostgresDynamicStateStore(
            self.connections,
            idempotency_secret=b"pv2-05a4-isolated-test-secret-32-bytes-minimum",
            clock=clock,
            lease_ttl_seconds=lease_ttl_seconds,
        )

    def make_controller(self, *, planner=None, executor=None, store=None):
        controller = self.harness.make_controller(
            planner=planner or FakeTwoStagePlanner(), state=store or self.store
        )
        if executor is not None:
            controller.executor = executor
        return controller

    def submit(self, controller, key):
        return controller.submit(
            question="Find the top region, then calculate its revenue.",
            scope_key="synthetic-user:synthetic-project",
            idempotency_key=key,
        )

    @staticmethod
    def settings(**updates):
        values = {
            "enabled": True,
            "heartbeat_interval_ms": 50,
            "operation_timeout_ms": 5_000,
            "shutdown_wait_ms": 50,
        }
        values.update(updates)
        return DynamicWorkerSettingsV1(**values)

    def _locked_renewal(self, *, cross_expiry):
        from concurrent.futures import ThreadPoolExecutor

        execution = self.submit(self.make_controller(), "locked-renewal").execution_id
        query = (
            "SELECT state_version, lease_owner, lease_fencing_token, lease_expires_at "
            "FROM agent_runtime.executions WHERE execution_id=%s"
        )
        with self.connections() as blocker, self.connections() as waiter, \
                ThreadPoolExecutor(max_workers=1) as pool:
            waiter.execute("SET statement_timeout = '5s'")
            waiter.commit()

            @contextmanager
            def waiting_connection():
                yield waiter

            store = PostgresDynamicStateStore(
                waiting_connection, idempotency_secret=self.store.secret,
                lease_ttl_seconds=self.store.lease_ttl_seconds,
            )
            lease = self.store.acquire_lease(execution, worker_id="worker-a")
            before = self.store.snapshot(execution)
            with blocker.transaction():
                row = blocker.execute(query + " FOR UPDATE", (execution,)).fetchone()
                expiry = row[3]
                future = pool.submit(
                    store.renew_lease, lease,
                    expected_checkpoint_version=before.checkpoint_version,
                )
                # Observe actual contention while the original lease is valid.
                while True:
                    blocked = blocker.execute(
                        "SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))",
                        (waiter.info.backend_pid,),
                    ).fetchone()[0]
                    self.assertLess(datetime.now(UTC), expiry)
                    if blocked:
                        break
                    self.assertFalse(future.done())
                    time.sleep(0.005)
                if cross_expiry:
                    time.sleep(max(0, (expiry - datetime.now(UTC)).total_seconds()))
                    self.assertGreaterEqual(datetime.now(UTC), expiry)
                self.assertFalse(future.done())

            if cross_expiry:
                with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
                    future.result(timeout=5)
            else:
                self.assertEqual(future.result(timeout=5), lease)
            after = blocker.execute(query, (execution,)).fetchone()
            self.assertEqual(after[:3], row[:3])
            self.assertEqual(self.store.snapshot(execution), before)
            if cross_expiry:
                self.assertEqual(after[3], expiry)
                successor = self.store.acquire_lease(execution, worker_id="worker-b")
                self.assertGreater(successor.fencing_token, lease.fencing_token)
                with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
                    store.renew_lease(lease, expected_checkpoint_version=row[0])
            else:
                self.assertGreater(after[3], expiry)

    def test_locked_renewal_across_expiry(self):
        self._locked_renewal(cross_expiry=True)

    def test_locked_renewal_before_expiry(self):
        self._locked_renewal(cross_expiry=False)

    def test_renewal_changes_only_expiry_not_checkpoint_or_fence(self):
        now = [datetime(2026, 12, 2, 0, 0, tzinfo=UTC)]
        store = self.new_store(clock=lambda: now[0], lease_ttl_seconds=5)
        controller = self.make_controller(store=store)
        submitted = self.submit(controller, "renew-shape")
        lease = store.acquire_lease(submitted.execution_id, worker_id="worker-a")
        before = store.snapshot(submitted.execution_id)
        with self.connections() as connection:
            expiry_before = connection.execute(
                "SELECT lease_expires_at FROM agent_runtime.executions WHERE execution_id=%s",
                (submitted.execution_id,),
            ).fetchone()[0]
        now[0] += timedelta(seconds=2)
        self.assertEqual(
            store.renew_lease(
                lease, expected_checkpoint_version=before.checkpoint_version
            ),
            lease,
        )
        after = store.snapshot(submitted.execution_id)
        with self.connections() as connection:
            expiry_after = connection.execute(
                "SELECT lease_expires_at FROM agent_runtime.executions WHERE execution_id=%s",
                (submitted.execution_id,),
            ).fetchone()[0]
        self.assertEqual(after.checkpoint_version, before.checkpoint_version)
        self.assertEqual(after.fencing_token, before.fencing_token)
        self.assertGreater(expiry_after, expiry_before)

    def test_long_tool_is_heartbeated_and_live_lease_blocks_takeover(self):
        controller = self.make_controller()
        blocking = BlockingExecutor(controller.executor)
        controller.executor = blocking
        submitted = self.submit(controller, "long-tool")
        runtime = DynamicWorkerRuntime(
            controller=controller, store=self.store, settings=self.settings()
        )
        result_holder = {}

        def run():
            result_holder["result"] = runtime.run(
                submitted.execution_id, question="q", worker_id="worker-a"
            )

        thread = Thread(target=run)
        thread.start()
        self.assertTrue(blocking.entered.wait(2), result_holder)
        time.sleep(1.15)
        with self.assertRaisesRegex(DynamicStateError, "dynamic_lease_unavailable"):
            self.new_store().acquire_lease(
                submitted.execution_id, worker_id="worker-b", force_takeover=True
            )
        blocking.release.set()
        thread.join(5)
        result = result_holder["result"]
        self.assertEqual(result.outcome, "completed", result)
        self.assertGreaterEqual(result.heartbeat_count, 10)
        self.assertEqual(result.receipt_count, 2)

    def test_long_planner_operation_is_heartbeated(self):
        controller = self.make_controller(planner=DelayedPlanner(0.2))
        submitted = self.submit(controller, "long-planner")
        result = DynamicWorkerRuntime(
            controller=controller, store=self.store, settings=self.settings()
        ).run(submitted.execution_id, question="q", worker_id="worker-a")
        self.assertEqual(result.outcome, "completed", result)
        self.assertGreaterEqual(result.heartbeat_count, 3)

    def test_checkpoint_cas_race_refreshes_once_without_losing_lease(self):
        controller = self.make_controller(planner=DelayedPlanner(0.15))
        submitted = self.submit(controller, "cas-refresh")
        original = self.store.renew_lease
        calls = [0]

        def conflict_once(lease, *, expected_checkpoint_version):
            calls[0] += 1
            if calls[0] == 1:
                raise DynamicStateError("dynamic_checkpoint_conflict")
            return original(
                lease, expected_checkpoint_version=expected_checkpoint_version
            )

        self.store.renew_lease = conflict_once
        result = DynamicWorkerRuntime(
            controller=controller, store=self.store, settings=self.settings()
        ).run(submitted.execution_id, question="q", worker_id="worker-a")
        self.assertEqual(result.outcome, "completed", result)
        self.assertGreaterEqual(calls[0], 2)

    def test_heartbeat_failure_fences_publication_and_recovery_is_conservative(self):
        controller = self.make_controller()
        blocking = BlockingExecutor(controller.executor)
        controller.executor = blocking
        submitted = self.submit(controller, "heartbeat-failure")
        holder = {}
        thread = Thread(
            target=lambda: holder.setdefault(
                "result",
                DynamicWorkerRuntime(
                    controller=controller, store=self.store, settings=self.settings()
                ).run(submitted.execution_id, question="q", worker_id="worker-a"),
            )
        )
        thread.start()
        self.assertTrue(blocking.entered.wait(2))
        original = self.store.renew_lease
        self.store.renew_lease = lambda *args, **kwargs: (_ for _ in ()).throw(
            RuntimeError("synthetic database outage")
        )
        thread.join(3)
        self.assertEqual(holder["result"].outcome, "lease_lost")
        blocking.release.set()
        time.sleep(0.1)
        self.store.renew_lease = original
        recovered = self.make_controller(store=self.new_store())
        result = recovered.run(
            submitted.execution_id,
            question="q",
            worker_id="worker-b",
            force_takeover=True,
        )
        self.assertEqual(result.execution.status, "blocked")
        self.assertEqual(result.execution.stop_reason, "dynamic_outcome_ambiguous")
        self.assertIsNone(result.execution.final_output)

    def test_graceful_stop_releases_lease_and_old_worker_cannot_write(self):
        controller = self.make_controller()
        blocking = BlockingExecutor(controller.executor)
        controller.executor = blocking
        submitted = self.submit(controller, "graceful-stop")
        stop = Event()
        holder = {}
        thread = Thread(
            target=lambda: holder.setdefault(
                "result",
                DynamicWorkerRuntime(
                    controller=controller, store=self.store, settings=self.settings()
                ).run(
                    submitted.execution_id,
                    question="q",
                    worker_id="worker-a",
                    stop_event=stop,
                ),
            )
        )
        thread.start()
        self.assertTrue(blocking.entered.wait(2))
        stop.set()
        thread.join(3)
        self.assertEqual(holder["result"].outcome, "graceful_stop")
        blocking.release.set()
        time.sleep(0.1)
        recovered = self.make_controller(store=self.new_store())
        result = recovered.run(
            submitted.execution_id, question="q", worker_id="worker-b"
        )
        self.assertEqual(result.execution.status, "blocked")
        self.assertEqual(result.execution.stop_reason, "dynamic_outcome_ambiguous")

    def test_expired_takeover_fences_old_worker_and_old_renewal(self):
        now = [datetime(2026, 12, 2, 0, 0, tzinfo=UTC)]
        store = self.new_store(clock=lambda: now[0], lease_ttl_seconds=2)
        controller = self.make_controller(store=store)
        submitted = self.submit(controller, "expired-takeover")
        old = store.acquire_lease(submitted.execution_id, worker_id="worker-a")
        old_version = store.snapshot(submitted.execution_id).checkpoint_version
        now[0] += timedelta(seconds=3)
        new = self.new_store(
            clock=lambda: now[0], lease_ttl_seconds=2
        ).acquire_lease(submitted.execution_id, worker_id="worker-b")
        self.assertGreater(new.fencing_token, old.fencing_token)
        with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
            store.renew_lease(
                old, expected_checkpoint_version=old_version
            )

    def test_no_new_migration_and_history_remains_compatible(self):
        root = Path(__file__).resolve().parents[2]
        migrations = sorted(path.name for path in (root / "migrations").glob("*.sql"))
        self.assertEqual(migrations[11:13], [
            "012_dynamic_planning_runtime.sql",
            "013_dynamic_planner_calls.sql",
        ])
        self.assertEqual(migrations[13:], ["014_dynamic_execution_shell.sql"])
        controller = self.make_controller()
        submitted = self.submit(controller, "history-compatible")
        result = controller.run(
            submitted.execution_id, question="q", worker_id="legacy-worker"
        )
        self.assertEqual(result.execution.status, "completed")
        self.assertEqual(result.receipt_count, 2)

    def test_frozen_gate_assets_match_implementation(self):
        root = Path(__file__).resolve().parents[2]
        folder = root / "eval" / "datasets" / "dynamic-worker-runtime-v1"
        freeze = json.loads((folder / "freeze-v1.json").read_text())
        from hashlib import sha256

        mapping = {
            "suite_sha256": folder / "cases-v1.json",
            "policy_sha256": folder / "policy-v1.json",
            "evaluator_sha256": root
            / "backend"
            / "planning"
            / "dynamic_worker_evaluation.py",
            "runtime_sha256": root
            / "backend"
            / "planning"
            / "dynamic_worker_runtime.py",
        }
        review = folder.parent / "review-fencing-v1"
        current = json.loads((review / "freeze-v2.json").read_text())
        mapping_v1 = {**mapping, "runtime_sha256": review / "runtime-v1.py.txt"}
        for key, path in mapping_v1.items():
            self.assertEqual(freeze[key], sha256(path.read_bytes()).hexdigest())
        self.assertEqual(current, {**freeze, "freeze_version": "dynamic-worker-runtime-freeze-v2",
                                   "runtime_sha256": current["runtime_sha256"]})
        freeze = current
        for key, path in mapping.items():
            self.assertEqual(freeze[key], sha256(path.read_bytes()).hexdigest())
        self.assertFalse(freeze["paid_execution_authorized"])
        self.assertEqual(freeze["semantic_quality_threshold"], 0.85)


if __name__ == "__main__":
    unittest.main()
