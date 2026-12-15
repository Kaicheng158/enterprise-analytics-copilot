"""EAC-REVIEW-01: force post-commit handoff and expiry inside transactions."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from threading import Event
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from backend.discovery.durable import Turn
from backend.planning.dynamic_planner_calls import PlannerCallLedgerError
from backend.planning.dynamic_state import DynamicStateError
from backend.planning.dynamic_worker_runtime import DynamicWorkerRuntime
from tests.db import test_discovery_durable as journal
from tests.db import test_dynamic_planner_calls as planner
from tests.db import test_dynamic_worker_runtime as worker


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base.setUpClass()
        cls.addClassCleanup(cls.base.doClassCleanups)

    def setUp(self):
        self.h = self.base("runTest")
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)


class Handoff(Fixture):
    base = worker.DynamicWorkerRuntimeDatabaseTests

    def setUp(self):
        super().setUp()
        self.store = self.h.store
        self.controller = self.h.make_controller()
        self.eid = self.h.submit(self.controller, self.id()).execution_id
        self.worker = DynamicWorkerRuntime(controller=self.controller, store=self.store,
                                           settings=self.h.settings())

    def execute(self):
        return self.worker.run(self.eid, question="q", worker_id="original")

    def test_commit_precedes_done_by_two_heartbeats(self):
        committed, resume = Event(), Event()
        original = self.controller.run
        heartbeat = self.worker._heartbeat_with_one_cas_refresh
        seen = []

        def pause(*args, **kwargs):
            result = original(*args, **kwargs)
            committed.set()
            if not resume.wait(4):
                raise RuntimeError("handoff barrier")
            return result

        def observe(lease):
            terminal = committed.is_set()
            try:
                return heartbeat(lease)
            finally:
                if terminal:
                    seen.append(lease.fencing_token)
                    if len(seen) == 2:
                        resume.set()

        self.controller.run = pause
        self.worker._heartbeat_with_one_cas_refresh = observe
        try:
            result = self.execute()
        finally:
            resume.set()
        self.assertEqual(result.outcome, "completed", result)
        self.assertEqual(result.receipt_count, 2)
        self.assertEqual(seen, [1, 1])

    def test_successor_result_cannot_complete_original(self):
        # Even an authentic durable result belongs only to the successor.
        original = self.controller.run
        first = self.store.acquire_lease(self.eid, worker_id="original")

        self.store.release_lease(first)
        successor = original(self.eid, question="q", worker_id="successor")
        # Simulate a descheduled owner resuming after the successor commits.
        with patch.object(self.store, "acquire_lease", return_value=first), \
                patch.object(self.controller, "run", return_value=successor):
            result = self.execute()
        latest = self.store.snapshot(self.eid)
        self.assertEqual(latest.status, "completed")
        self.assertGreater(latest.fencing_token, first.fencing_token)
        self.assertEqual(result.outcome, "lease_lost", result)

    def test_expiry_after_receipt_insert_rolls_back_both(self):
        now = datetime.now(UTC)
        self.store.clock = lambda: now
        lease = self.store.acquire_lease(self.eid, worker_id="original")
        before = self.store.snapshot(self.eid)
        factory = self.store.connection_factory

        @contextmanager
        def late():
            nonlocal now
            with factory() as conn:
                execute = conn.execute

                def advance(query, *args, **kwargs):
                    nonlocal now
                    result = execute(query, *args, **kwargs)
                    if "INSERT INTO" in str(query) and "step_receipts" in str(query):
                        now += timedelta(seconds=2)
                    return result

                with patch.object(conn, "execute", advance):
                    yield conn

        with patch.object(self.store, "connection_factory", late):
            with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
                self.store.start_step(
                    lease, active_revision_sha256=before.active_revision_sha256,
                    expected_checkpoint_version=before.checkpoint_version,
                    step_id="s1", now_ms=self.controller.clock_ms(),
                    action_name="test", input_payload={}, idempotency_token="a"*64,
                )
        self.assertEqual(self.store.snapshot(self.eid), before)
        with factory() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM agent_runtime.step_receipts "
                                          "WHERE execution_id=%s", (self.eid,)).fetchone(), (0,))


class WriteFence(Fixture):
    base = journal.DurableDiscoveryTests

    def setUp(self):
        super().setUp()
        self.store, self.eid = self.h.store, self.h.eid
        self.store.lease_ttl_seconds = 1
        self.now = datetime.now(UTC)
        self.store.clock = lambda: self.now
        self.lease = self.store.acquire_lease(self.eid, worker_id="worker-a")
        self.prior = self.store.snapshot(self.eid)

    def record(self):
        return self.store.record(self.lease, self.prior, Turn(request="a"*64))

    def terminal(self):
        return self.store.finish_execution(
            self.lease, expected_checkpoint_version=self.prior.checkpoint_version,
            expected_active_revision_sha256=self.prior.active_revision_sha256,
            status="blocked", reason="synthetic", final_output=None,
            now_ms=int(self.now.timestamp()*1000),
        )

    def advance(self, method, seconds):
        original = getattr(self.store, method)

        def late(*args, **kwargs):
            result = original(*args, **kwargs)
            if method != "_latest_payload" or kwargs.get("lock"):
                self.now += timedelta(seconds=seconds)
            return result
        return patch.object(self.store, method, late)

    def reject(self, operation):
        with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
            operation()
        self.assertEqual(self.store.snapshot(self.eid), self.prior)

    def test_control(self):
        with self.advance("_latest_payload", 0):
            self.record()
        self.assertEqual(len(self.store.snapshot(self.eid).turns), 1)

    def test_record_after_second_lock(self):
        with self.advance("_latest_payload", 2):
            self.reject(self.record)

    def test_terminal_at_boundary(self):
        with self.advance("_guard", 1):
            self.reject(self.terminal)

    def test_release_after_second_lock(self):
        with self.advance("_latest_payload", 2):
            self.reject(lambda: self.store.release_lease(self.lease))

    def test_real_checkpoint_lock_crosses_expiry(self):
        self.store.clock = lambda: datetime.now(UTC)
        with self.h.connections() as blocker, self.h.connections() as waiter, \
                ThreadPoolExecutor(max_workers=1) as pool:
            waiter.execute("SET statement_timeout = '5s'")
            waiter.commit()
            pid = waiter.info.backend_pid

            @contextmanager
            def connected():
                yield waiter

            with patch.object(self.store, "connection_factory", connected):
                with blocker.transaction():
                    blocker.execute("SELECT sequence FROM agent_runtime.checkpoints "
                                    "WHERE execution_id=%s FOR UPDATE", (self.eid,))
                    future = pool.submit(self.terminal)
                    deadline = monotonic()+2
                    while not blocker.execute(
                        "SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", (pid,)
                    ).fetchone()[0]:
                        self.assertLess(monotonic(), deadline)
                        self.assertFalse(future.done())
                        sleep(0.005)
                    expiry = self.now + timedelta(seconds=1)
                    self.assertLess(datetime.now(UTC), expiry)
                    sleep(max(0, (expiry - datetime.now(UTC)).total_seconds()))
                    self.assertGreaterEqual(datetime.now(UTC), expiry)
                with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
                    future.result(timeout=5)
        self.assertEqual(self.store.snapshot(self.eid), self.prior)


class LedgerFence(Fixture):
    base = planner.DynamicPlannerCallDatabaseTests

    def test_expired_reservation_rolls_back_ledger_and_budget(self):
        before = self.h.runtime.snapshot(self.h.execution_id)
        original = self.h.ledger._checkpoint

        def late(*args, **kwargs):
            self.h.db_now += timedelta(seconds=6)
            return original(*args, **kwargs)

        with patch.object(self.h.ledger, "_checkpoint", late):
            with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_stale_fence"):
                self.h.reserve()
        self.assertFalse(self.h._call_ids())
        self.assertEqual(self.h.runtime.snapshot(self.h.execution_id), before)
