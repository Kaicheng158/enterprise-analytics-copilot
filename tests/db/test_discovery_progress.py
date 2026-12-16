"""Disposable PostgreSQL checks with controlled gaps between journal decisions."""
from datetime import UTC, datetime, timedelta
from unittest import TestCase
from unittest.mock import patch

from backend.planning.dynamic_state import DynamicStateError
from tests.db import test_discovery_durable as durable


class ProgressTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = durable.DurableDiscoveryTests
        cls.base.setUpClass()
        cls.addClassCleanup(cls.base.doClassCleanups)

    def setUp(self):
        self.h = self.base("runTest")
        self.h.setUp()
        self.now = datetime.now(UTC)
        self.h.store.clock = lambda: self.now
        self.h.store.lease_ttl_seconds = 1
        self.lease = self.h.store.acquire_lease(self.h.eid,worker_id="first")
        self.mock = self.h.controller.mock

    def run_direct(self):
        return self.h.controller.run(self.h.eid,question="compare",worker_id="first")

    def test_progress_across_original_expiry_without_background_thread(self):
        def slow(payload):
            self.now += timedelta(milliseconds=270)
            return self.mock(payload)

        self.h.controller.mock = slow
        with patch.object(self.h.store,"renew_lease",wraps=self.h.store.renew_lease) as renew:
            result = self.run_direct()
            self.assertEqual(result.execution.status,"completed")
            self.assertGreaterEqual(renew.call_count,1)
            count = renew.call_count
            self.assertEqual(self.h.controller.read(self.h.eid,"compare")["status"],"verified")
            self.assertEqual(renew.call_count,count)
        self.assertEqual(len(self.h.sizes),4)
        self.assertEqual(result.receipt_count,2)
        self.assertEqual(result.execution.fencing_token,self.lease.fencing_token)

    def test_expired_response_cannot_renew_or_publish(self):
        def expired(payload):
            self.now += timedelta(seconds=1)
            return self.mock(payload)

        self.h.controller.mock = expired
        with self.assertRaisesRegex(DynamicStateError,"dynamic_stale_fence"):
            self.run_direct()
        self.assertIsNone(self.h.store.snapshot(self.h.eid).turns[0].decision)
        self.assertEqual(self.h.execute().outcome,"blocked")
        self.assertEqual(len(self.h.sizes),1)

    def test_takeover_during_call_preserves_new_owner(self):
        def transfer(payload):
            self.now += timedelta(seconds=2)
            self.h.store.acquire_lease(self.h.eid,worker_id="other")
            return self.mock(payload)

        self.h.controller.mock = transfer
        with self.assertRaisesRegex(DynamicStateError,"dynamic_stale_fence"):
            self.run_direct()
        snap = self.h.store.snapshot(self.h.eid)
        self.assertEqual(snap.lease_owner,"other")
        self.assertGreater(snap.fencing_token,self.lease.fencing_token)
        self.assertIsNone(snap.turns[0].decision)
        self.assertEqual(len(self.h.sizes),1)
