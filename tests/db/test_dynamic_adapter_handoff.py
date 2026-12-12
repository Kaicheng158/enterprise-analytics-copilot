"""Versioned terminal-handoff coverage; v1 integration source stays frozen."""
from tests.db import test_dynamic_adapter_integration as base
from tests.db import test_dynamic_mock_integration as previous
from backend.planning.dynamic_worker_terminal_handoff import TerminalAwareDynamicWorker
from unittest.mock import patch
from threading import Event, Thread


class DynamicAdapterHandoffTests(base.DynamicAdapterIntegrationTests):
    def setUp(self):
        super().setUp()
        replacement = patch.object(previous, 'DynamicWorkerRuntime', TerminalAwareDynamicWorker)
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_terminal_handoff_waits_without_false_lease_loss(self):
        from backend.planning.dynamic_worker_runtime import DynamicWorkerSettingsV1
        controller = self.controller(); submitted = self.submit(controller)
        original = controller.run
        committed, release, observed = Event(), Event(), Event()
        def delayed(*args, **kwargs):
            result = original(*args, **kwargs)
            committed.set()
            if not release.wait(5): raise RuntimeError('test_release_missing')
            return result
        controller.run = delayed
        worker = TerminalAwareDynamicWorker(controller=controller, store=self.store,
            settings=DynamicWorkerSettingsV1(enabled=True, heartbeat_interval_ms=50, shutdown_wait_ms=0))
        heartbeat = worker._heartbeat_with_one_cas_refresh
        def checked(lease):
            result = heartbeat(lease)
            if committed.is_set(): observed.set()
            return result
        worker._heartbeat_with_one_cas_refresh = checked
        results = []
        thread = Thread(target=lambda: results.append(worker.run(submitted.execution_id,
            question='Find the top region and its revenue.', worker_id='worker-one')))
        thread.start()
        try:
            self.assertTrue(committed.wait(5))
            self.assertTrue(observed.wait(2))
            self.assertEqual(results, [])
            self.assertEqual(self.store.snapshot(submitted.execution_id).status, 'completed')
        finally:
            release.set(); thread.join(5)
        self.assertEqual(results[0].outcome, 'completed')
        self.assertEqual(results[0].receipt_count, 2)
