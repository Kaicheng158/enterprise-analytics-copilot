"""Synthetic journal and worker integration in a disposable PostgreSQL DB."""
import unittest
from uuid import uuid4

from backend.discovery.core import Catalog, Stop
from backend.discovery.durable import DiscoveryStore, LocalDiscovery
from backend.planning.dynamic_state import DynamicStateError
from backend.planning.dynamic_worker_runtime import DynamicWorkerRuntime, DynamicWorkerSettingsV1
from scripts.evaluate_discovery import Memory, respond
from scripts.evaluate_mix import fixture, scripted
from tests.db import test_dynamic_worker_runtime as worker


class DurableDiscoveryTests(unittest.TestCase):
    base = worker.DynamicWorkerRuntimeDatabaseTests
    setUpClass = classmethod(base.setUpClass.__func__)
    cleanup_database = classmethod(base.cleanup_database.__func__)
    connections = base.connections

    def setUp(self):
        self.store = DiscoveryStore(self.connections, idempotency_secret=b"d" * 32)
        self.rows = fixture(2, 2, 0)
        self.source = Memory(self.rows)
        self.sizes = []
        fields = ("events", "exposure")
        catalog = Catalog(("0", "1"), (("events", "hits"), ("exposure", "samples")),
                          (fields,), allow_mix=True, required_mix=fields)
        self.controller = LocalDiscovery(self.store, catalog, self.source,
                                         scripted(fields, self.sizes))
        self.key = uuid4().hex
        self.eid = self.controller.submit("compare", self.key).execution_id

    def execute(self):
        runtime = DynamicWorkerRuntime(
            controller=self.controller, store=self.store,
            settings=DynamicWorkerSettingsV1(enabled=True, heartbeat_interval_ms=50),
        )
        return runtime.run(self.eid, question="compare", worker_id="worker-" + uuid4().hex)

    def test_replay_and_scope(self):
        result = self.execute()
        self.assertEqual(result.outcome, "completed", result)
        snap = self.controller.submit("compare", self.key)
        self.assertEqual(snap.execution_id, self.eid)
        self.assertEqual(len(snap.turns), 4)
        self.assertEqual(snap.budget.input_tokens, 24000)
        self.assertEqual(snap.budget.output_tokens, 3200)
        self.assertEqual(snap.budget.estimated_cost_microusd, 0)
        self.assertEqual(self.controller.read(self.eid, "compare")["status"], "verified")
        self.assertNotEqual(self.execute().outcome, "completed")
        with self.assertRaises(DynamicStateError):
            self.controller.submit("different", self.key)
        self.rows[0]["events"] += 1
        with self.assertRaises(Stop):
            self.controller.read(self.eid, "compare")
        self.assertEqual(len(self.sizes), 4)

    def test_unknown_stops(self):
        def timeout(raw):
            self.sizes.append(len(raw))
            raise TimeoutError()

        self.controller.mock = timeout
        self.assertEqual(self.execute().outcome, "blocked")
        self.execute()
        snap = self.store.snapshot(self.eid)
        self.assertEqual(snap.stop_reason, "outcome_unknown")
        self.assertIsNone(snap.turns[0].decision)
        self.assertEqual(len(self.sizes), 1)
        with self.assertRaises(Stop):
            self.controller.read(self.eid, "compare")

    def crash_after_write(self, number):
        original = self.store.record

        def record(*args):
            saved = original(*args)
            if saved.checkpoint_version == number:
                raise RuntimeError("synthetic crash")
            return saved

        self.store.record = record
        lease = self.store.acquire_lease(self.eid, worker_id="first")
        with self.assertRaisesRegex(RuntimeError, "synthetic crash"):
            self.controller.run(self.eid, question="compare", worker_id="first")
        self.store.release_lease(lease)
        self.store.record = original

    def test_reserved_after_crash_never_dispatches(self):
        self.crash_after_write(2)
        self.assertEqual(self.execute().outcome, "blocked")
        self.assertEqual(self.sizes, [])
        self.assertEqual(self.store.snapshot(self.eid).budget.input_tokens, 6000)

    def test_completed_after_crash_reuses_decision(self):
        self.crash_after_write(3)
        self.assertEqual(self.execute().outcome, "completed")
        self.assertEqual(len(self.sizes), 4)
        self.assertEqual(self.store.snapshot(self.eid).budget.input_tokens, 24000)

    def test_reject_unknown_fields_without_retaining_text(self):
        self.controller.mock = lambda raw: respond({"reason": "private-test-text"})
        self.assertEqual(self.execute().outcome, "blocked")
        self.assertNotIn("private-test-text", self.store.snapshot(self.eid).model_dump_json())

    def test_corrupt_checkpoint(self):
        with self.connections() as conn, conn.transaction():
            conn.execute("UPDATE agent_runtime.checkpoints SET state_sha256=%s "
                         "WHERE execution_id=%s", ("0"*64, self.eid))
        with self.assertRaisesRegex(DynamicStateError, "discovery_checkpoint_integrity"):
            self.store.snapshot(self.eid)


class AuthorizedJournalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tests.db.test_discovery import DiscoveryDB
        cls.fixture = DiscoveryDB
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.doClassCleanups)

    def test_real_aggregate_replay_and_revocation(self):
        from tests.test_discovery import driver, probe, finish
        h = self.fixture("runTest")
        h.setUp()
        self.addCleanup(h.doCleanups)
        store = DiscoveryStore(h.fixture("runTest").connections, idempotency_secret=b"j"*32)
        session = LocalDiscovery(store, h.cat, h.source, driver(probe("revenue"), finish))
        eid = session.submit("compare", uuid4().hex).execution_id
        runtime = DynamicWorkerRuntime(controller=session, store=store,
                                       settings=DynamicWorkerSettingsV1(enabled=True))
        run = runtime.run(eid, question="compare", worker_id="worker-authorized")
        self.assertEqual(run.outcome, "completed", run)
        result = session.read(eid, "compare")
        self.assertEqual(result["claims"][0]["delta"], "40")
        self.assertEqual(result["claims"][0]["receipts"], [result["trace"][0]["receipt"]])
        h.source.context = h.source.context.model_copy(update={"authorization_version": 99})
        with self.assertRaises(Stop):
            session.read(eid, "compare")
