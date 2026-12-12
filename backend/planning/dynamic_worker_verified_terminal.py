"""Verified terminal handoff v2. Reuses the frozen bounded Worker run loop."""
from .dynamic_worker_runtime import DynamicWorkerRuntime, DynamicWorkerRunResultV1
from .dynamic_completion_verification import verified_terminal
from .dynamic_state import DynamicStateError


class VerifiedTerminalDynamicWorker(DynamicWorkerRuntime):
    def run(self, execution_id, *, question, worker_id, stop_event=None, force_takeover=False):
        # Same-worker acquisition by the existing loop is idempotent: no new fence.
        try:
            lease = self.store.acquire_lease(execution_id, worker_id=worker_id, force_takeover=force_takeover)
        except DynamicStateError:
            return super().run(execution_id, question=question, worker_id=worker_id,
                stop_event=stop_event, force_takeover=force_takeover)
        result = super().run(execution_id, question=question, worker_id=worker_id,
            stop_event=stop_event, force_takeover=force_takeover)
        return self._reconcile_result(result, lease)

    def _heartbeat_with_one_cas_refresh(self, lease):
        try:
            return super()._heartbeat_with_one_cas_refresh(lease)
        except DynamicStateError as error:
            if error.code not in {'dynamic_stale_fence', 'dynamic_execution_terminal'}:
                raise
            # Check AFTER the failed renewal; completion may race any earlier read.
            proof = verified_terminal(self.store, lease, self.controller.authorization_context)
            if proof is None:
                raise
            return lease, False  # no write, no renewal, no premature thread success

    def _reconcile_result(self, result, lease):
        try:
            proof = verified_terminal(self.store, lease, self.controller.authorization_context)
        except DynamicStateError as error:
            return result.model_copy(update={'outcome': 'lease_lost' if error.code == 'dynamic_stale_fence' else 'failed',
                'safe_error_code': error.code})
        except Exception:
            return result.model_copy(update={'outcome': 'failed', 'safe_error_code': 'dynamic_completion_unknown'})
        if proof is None:
            if result.outcome == 'completed':
                return result.model_copy(update={'outcome':'failed', 'safe_error_code':'dynamic_completion_unknown'})
            return result
        snapshot, count = proof
        return DynamicWorkerRunResultV1(execution_id=lease.execution_id, outcome=snapshot.status,
            heartbeat_count=result.heartbeat_count, checkpoint_version=snapshot.checkpoint_version,
            receipt_count=count, safe_error_code=None if snapshot.status=='completed' else snapshot.stop_reason)
