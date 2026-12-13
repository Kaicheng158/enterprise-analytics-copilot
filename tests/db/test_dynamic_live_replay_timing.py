"""Controlled reproduction of historical direct-controller replay lease expiry.

No sleep or weaker assertion: advance the injected database clock at replay.
The old direct-controller fixture has a two-second lease and no Heartbeat.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import unittest
from tests.db import test_dynamic_adapter_handoff as historical
from backend.planning.dynamic_controller import InjectedCrash
from backend.planning.dynamic_state import DynamicStateError
from backend.planning.dynamic_worker_verified_terminal import VerifiedTerminalDynamicWorker
from backend.planning.dynamic_worker_runtime import DynamicWorkerSettingsV1


class LiveReplayTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        historical.DynamicAdapterHandoffTests.setUpClass()
        cls.addClassCleanup(historical.DynamicAdapterHandoffTests.doClassCleanups)

    def test_expired_direct_replay_rejected_then_worker_recovers_once(self):
        h=historical.DynamicAdapterHandoffTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        # Keep injected store times behind the ToolExecutor's real completion
        # clock; advancing a fake store into the future invalidates Receipt time.
        now=[datetime.now(timezone.utc)-timedelta(seconds=10)]
        h.now=lambda:now[0]
        def crash(number):
            if number==0:raise InjectedCrash('synthetic_completed_draft')
        h.after=crash;c=h.controller();s=h.submit(c)
        with self.assertRaises(InjectedCrash):h.run_execution(c,s.execution_id)
        self.assertEqual(h.ledger.for_revision(s.execution_id,0).state,'completed')
        h.after=None;original=h.ledger.usable_draft
        def replay_then_expire(call_id):
            draft=original(call_id);now[0]+=timedelta(seconds=2)
            return draft
        with patch.object(h.ledger,'usable_draft',side_effect=replay_then_expire):
            with self.assertRaisesRegex(DynamicStateError,'stale_fence'):
                h.run_execution(h.controller(),s.execution_id)
        self.assertEqual(len(h.requests),1)
        self.assertEqual(h.store.list_receipts(s.execution_id),())
        self.assertNotEqual(h.store.snapshot(s.execution_id).status,'completed')
        worker=VerifiedTerminalDynamicWorker(controller=h.controller(),store=h.store,
            settings=DynamicWorkerSettingsV1(enabled=True,heartbeat_interval_ms=50))
        result=worker.run(s.execution_id,question='Find the top region and its revenue.',worker_id='recovery-worker')
        self.assertEqual((result.outcome,result.receipt_count,len(h.requests)),('completed',2,3),result)
        self.assertEqual(h.store.snapshot(s.execution_id).final_output['rows'][0]['measures'][0]['result']['value'],'240.00')
