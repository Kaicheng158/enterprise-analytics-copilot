"""Deterministic terminal proof and post-renewal race cases, isolated PostgreSQL."""
from unittest.mock import patch
from psycopg import sql

from tests.db import test_dynamic_adapter_handoff as candidate
from tests.db import test_dynamic_mock_integration as previous
from backend.planning.dynamic_worker_verified_terminal import VerifiedTerminalDynamicWorker
from backend.planning.dynamic_worker_runtime import DynamicWorkerRuntime, DynamicWorkerSettingsV1, DynamicWorkerRunResultV1
from backend.planning.dynamic_completion_verification import verified_terminal
from backend.planning.dynamic_state import DynamicStateError


class DynamicVerifiedHandoffTests(candidate.DynamicAdapterHandoffTests):
    def setUp(self):
        super().setUp()
        for module in (previous, candidate):
            name = 'DynamicWorkerRuntime' if module is previous else 'TerminalAwareDynamicWorker'
            replacement = patch.object(module, name, VerifiedTerminalDynamicWorker)
            replacement.start(); self.addCleanup(replacement.stop)

    def completed(self):
        controller = self.controller(); submitted = self.submit(controller)
        lease = self.store.acquire_lease(submitted.execution_id, worker_id='worker-one')
        result = self.worker(controller).run(submitted.execution_id,
            question='Find the top region and its revenue.', worker_id='worker-one')
        self.assertEqual(result.outcome, 'completed', result)
        return controller, lease

    def worker(self, controller):
        return VerifiedTerminalDynamicWorker(controller=controller, store=self.store,
            settings=DynamicWorkerSettingsV1(enabled=True,heartbeat_interval_ms=50,shutdown_wait_ms=0))

    def test_completion_between_heartbeat_reads(self):
        controller = self.controller(); submitted = self.submit(controller)
        lease = self.store.acquire_lease(submitted.execution_id, worker_id='worker-one')
        worker = self.worker(controller)
        def commit_then_stale(*args):
            self.assertEqual(self.store.snapshot(lease.execution_id).status,'running')
            controller.run(lease.execution_id,question='Find the top region and its revenue.',worker_id='worker-one')
            raise DynamicStateError('dynamic_stale_fence')
        with patch.object(DynamicWorkerRuntime,'_heartbeat_with_one_cas_refresh',commit_then_stale):
            self.assertEqual(worker._heartbeat_with_one_cas_refresh(lease),(lease,False))
        snapshot,count=verified_terminal(self.store,lease,self.h.context)
        self.assertEqual((snapshot.status,count),('completed',2))

    def test_committed_result_survives_controller_exception(self):
        controller = self.controller(); submitted = self.submit(controller)
        original=controller.run
        def crash_after_commit(*args,**kwargs):
            original(*args,**kwargs)
            raise RuntimeError('synthetic postcommit crash')
        controller.run=crash_after_commit
        result=self.worker(controller).run(submitted.execution_id,question='Find the top region and its revenue.',worker_id='worker-one')
        self.assertEqual((result.outcome,result.receipt_count,result.safe_error_code),('completed',2,None))

    def test_older_fence_cannot_claim_terminal_success(self):
        controller,lease=self.completed()
        with self.assertRaisesRegex(DynamicStateError,'dynamic_stale_fence'):
            verified_terminal(self.store,lease.model_copy(update={'fencing_token':lease.fencing_token-1}),self.h.context)
        with self.assertRaises(DynamicStateError):
            self.store.renew_lease(lease,expected_checkpoint_version=self.store.snapshot(lease.execution_id).checkpoint_version)

    def test_terminal_receipt_corruption_is_unknown(self):
        controller,lease=self.completed()
        with self.connections() as conn:
            conn.execute("UPDATE agent_runtime.step_receipts SET output_sha256=%s WHERE execution_id=%s",('0'*64,lease.execution_id))
        with self.assertRaisesRegex(DynamicStateError,'dynamic_completion_unknown'):
            verified_terminal(self.store,lease,self.h.context)

    def test_terminal_checkpoint_corruption_is_unknown(self):
        controller,lease=self.completed()
        with self.connections() as conn:
            conn.execute("UPDATE agent_runtime.checkpoints SET state_sha256=%s WHERE execution_id=%s",('0'*64,lease.execution_id))
        with self.assertRaisesRegex(DynamicStateError,'dynamic_completion_unknown'):
            verified_terminal(self.store,lease,self.h.context)

    def test_terminal_revocation_blocks_publication(self):
        controller,lease=self.completed(); self.h.authorized=False
        with self.assertRaisesRegex(DynamicStateError,'dynamic_authorization_changed'):
            verified_terminal(self.store,lease,self.h.context)

    def test_database_unavailable_is_unknown_not_completed(self):
        controller,lease=self.completed()
        apparent=DynamicWorkerRunResultV1(execution_id=lease.execution_id,outcome='completed',heartbeat_count=0,checkpoint_version=0,receipt_count=2)
        with patch.object(self.store,'connection_factory',side_effect=RuntimeError('synthetic outage')):
            result=self.worker(controller)._reconcile_result(apparent,lease)
        self.assertEqual((result.outcome,result.safe_error_code),('failed','dynamic_completion_unknown'))

    def test_nonterminal_state_does_not_prove_completion(self):
        controller=self.controller(); submitted=self.submit(controller)
        lease=self.store.acquire_lease(submitted.execution_id,worker_id='worker-one')
        self.assertIsNone(verified_terminal(self.store,lease,self.h.context))
        with patch.object(DynamicWorkerRuntime,'_heartbeat_with_one_cas_refresh',side_effect=DynamicStateError('dynamic_stale_fence')):
            with self.assertRaisesRegex(DynamicStateError,'dynamic_stale_fence'):
                self.worker(controller)._heartbeat_with_one_cas_refresh(lease)
