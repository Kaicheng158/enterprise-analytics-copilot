"""Simulate time spent waiting for the execution row without sleeping."""
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from backend.planning.dynamic_postgres_store import PostgresDynamicStateStore
from backend.planning.dynamic_state import DynamicStateError


class LeaseTimingTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.conn = Mock()
        self.conn.transaction.return_value = nullcontext()
        self.store = PostgresDynamicStateStore(
            lambda: nullcontext(self.conn), clock=lambda: self.now,
            idempotency_secret=b'x' * 32)
        self.lease = SimpleNamespace(worker_id="private-worker", fencing_token=3,
                                     execution_id="private-execution")

    def test_wait_crosses_expiry(self):
        def locked():
            self.now += timedelta(seconds=1)
            return ("running", 7, self.lease.worker_id, self.now, 3)

        self.conn.execute.return_value.fetchone.side_effect = locked
        with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
            self.store.renew_lease(self.lease, expected_checkpoint_version=7)
        self.assertEqual(self.conn.execute.call_count, 1)

    def test_diagnostics_preserve_precedence_and_redact(self):
        for owner, token, code in [
            ("other", 3, "dynamic_stale_fence"),
            (self.lease.worker_id, 4, "dynamic_stale_fence"),
            (self.lease.worker_id, 3, "dynamic_checkpoint_conflict"),
        ]:
            row = ("running", 8, owner, self.now + timedelta(seconds=1), token)
            self.conn.execute.return_value.fetchone.return_value = row
            with self.assertLogs("backend.planning.dynamic_postgres_store") as logs:
                with self.assertRaisesRegex(DynamicStateError, code):
                    self.store.renew_lease(self.lease, expected_checkpoint_version=7)
            self.assertNotIn("private", logs.output[0])
            self.assertIn("version_delta=1", logs.output[0])
            self.assertIn(f"owner_changed={owner != self.lease.worker_id}", logs.output[0])
            self.assertIn(f"fence_changed={token != 3}", logs.output[0])
