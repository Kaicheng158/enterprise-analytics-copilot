"""No background worker. Progress can span leases, a stalled decision cannot."""
from datetime import UTC, datetime, timedelta
import unittest

from backend.planning.dynamic_state import DynamicStateError
from tests.db import test_dynamic_worker_runtime as worker


class DirectProgress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = worker.DynamicWorkerRuntimeDatabaseTests
        cls.base.setUpClass()
        cls.addClassCleanup(cls.base.doClassCleanups)

    def setUp(self):
        h = self.base("runTest")
        h.setUp()
        self.addCleanup(h.doCleanups)
        self.now = datetime.now(UTC)
        self.store = h.new_store(clock=lambda: self.now)
        self.controller = h.make_controller(store=self.store)
        self.eid = h.submit(self.controller, self.id()).execution_id
        self.calls = 0

    def execute(self, stall):
        decide = self.controller.planner.decide

        def timed(**kwargs):
            result = decide(**kwargs)
            self.calls += 1
            self.now += timedelta(milliseconds=stall)
            return result

        self.controller.planner.decide = timed
        return self.controller.run(self.eid, question="q", worker_id="legacy-worker")

    def test_two_bounded_decisions_cross_original_expiry(self):
        result = self.execute(600)
        self.assertEqual(self.calls, 2)
        self.assertEqual(result.execution.status, "completed")
        self.assertEqual(result.execution.fencing_token, 1)
        self.assertEqual(result.receipt_count, 2)
        self.assertEqual(result.execution.checkpoint_version, 9)

    def test_one_stalled_decision_cannot_revive(self):
        with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
            self.execute(1000)
        self.assertEqual(self.calls, 1)
        self.assertIsNone(self.store.snapshot(self.eid).final_output)
        successor = self.store.acquire_lease(self.eid, worker_id="successor")
        self.assertEqual(successor.fencing_token, 2)

    def test_fast_path_does_not_renew(self):
        self.store.renew_lease = lambda *a, **kw: self.fail("unexpected renewal")
        self.assertEqual(self.execute(10).execution.status, "completed")
