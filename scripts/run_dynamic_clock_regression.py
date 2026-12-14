"""Explicit deterministic fixture adapter; original tests/assertions stay intact.

Only four direct-controller transaction/reference tests use a controlled clock.
Worker heartbeat, expiry, takeover and fencing tests retain their own clocks.
This is a separate diagnostic run, not a rewrite of historical test evidence.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import unittest
from unittest.mock import patch

METHODS = frozenset({
    'test_activation_transaction_rolls_back',
    'test_crash_completed_draft_replay',
    'test_replan_crash_reuses_draft_and_receipt',
    'test_invalid_reference',
})


def main():
    suite = unittest.defaultTestLoader.discover('tests/db', pattern='test_*.py')
    # Discover uses short module names, while inherited tests use package names.
    import sys
    from tests.db.test_dynamic_mock_integration import DynamicMockIntegrationTests
    classes = {DynamicMockIntegrationTests}
    for name, module in tuple(sys.modules.items()):
        if name.endswith('test_dynamic_mock_integration'):
            classes.add(module.DynamicMockIntegrationTests)
    from contextlib import ExitStack
    adapted = []
    with ExitStack() as stack:
        for cls in classes:
            original = cls.setUp
            def setup(self, original=original):
                original(self)
                if self._testMethodName in METHODS:
                    fixed = datetime.now(timezone.utc) - timedelta(seconds=10)
                    self.now = lambda: fixed
                    adapted.append(self.id())
            stack.enter_context(patch.object(cls, 'setUp', setup))
        result = unittest.TextTestRunner(verbosity=1).run(suite)
    evidence = dict(mode='controlled-clock-diagnostic', tests=result.testsRun,
                    failures=len(result.failures), errors=len(result.errors),
                    skipped=len(result.skipped), adapted=adapted,
                    assertions='unchanged', real_time_worker_tests='unchanged')
    print(json.dumps(evidence, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == '__main__':
    main()
