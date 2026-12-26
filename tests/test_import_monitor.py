"""The import guard must stop an unmeasured child and disclose only bounded failure codes."""
import signal
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from backend.local_tables import routes


class ImportMonitorTests(TestCase):
    def check_process(self, *, sample=None, seconds=1, code=-signal.SIGKILL, exited=False):
        folder = Path(self.enterContext(TemporaryDirectory()))
        routes.write(folder / "progress", {"stage": "ready"})
        with patch.object(routes.subprocess, "Popen") as spawn, \
                patch.object(routes, "worker_sample") as measure, \
                patch.object(routes, "time") as clock:
            child = spawn.return_value
            child.poll.return_value = code if exited else None
            child.wait.return_value = code
            clock.monotonic.side_effect = [0, seconds]
            if isinstance(sample, Exception):
                measure.side_effect = sample
            else:
                measure.return_value = sample
            routes.process(folder)
            self.assertEqual(child.kill.call_count, int(not exited))
            child.wait.assert_called_once()
        return routes.load(folder / "progress")

    def test_over_limit_and_unavailable_sample_fail_closed(self):
        for sample in (None, 0, -1, b"", b"not an rss", OSError("private"), subprocess.TimeoutExpired("private", 2)):
            with self.subTest(sample=sample):
                self.assertEqual(self.check_process(sample=sample), dict(stage="failed", reason="import_monitor"))
        self.assertEqual(self.check_process(sample=768*1024+1), dict(stage="failed", reason="import_memory"))
        self.assertEqual(self.check_process(seconds=241), dict(stage="failed", reason="import_timeout"))

    def test_exit_signal_and_success(self):
        for sig, reason in ((signal.SIGXCPU, "import_timeout"), (signal.SIGALRM, "import_timeout"),
                            (signal.SIGXFSZ, "import_output"), (signal.SIGKILL, "interrupted")):
            self.assertEqual(self.check_process(code=-sig, exited=True), dict(stage="failed", reason=reason))
            self.assertIn(reason, routes.RETRY_REASONS)
        self.assertEqual(self.check_process(code=0, exited=True), dict(stage="ready"))

    def test_child_finished_during_sampling_and_exact_boundary(self):
        for sample in (None, 768 * 1024):
            child = MagicMock()
            child.poll.side_effect = [None, None, 0] if sample is None else [None, None, None, 0]
            with patch.object(routes, "time") as clock, patch.object(routes, "worker_sample", return_value=sample):
                clock.monotonic.return_value = 240
                self.assertIsNone(routes._monitor_import(child, 0))

    def test_launch_failure_is_recoverable_without_exposing_error(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        with patch.object(routes.subprocess, "Popen", side_effect=OSError("private")):
            routes.process(folder)
        self.assertEqual(routes.load(folder / "progress"), dict(stage="failed", reason="interrupted"))
