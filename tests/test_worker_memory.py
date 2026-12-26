"""Diagnostics for the macOS fallback. Only measure a disposable test child."""
import subprocess
import sys
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

from backend.worker_memory import worker_sample
from backend.datasets import Column, FileSpec, ParseFailure, ParseSettings, parse_file


class WorkerMemoryTests(TestCase):
    def test_native_sample_when_process_listing_unavailable(self):
        with patch("backend.worker_memory.sys.platform", "darwin"), \
                patch("backend.worker_memory.subprocess.run", side_effect=PermissionError), \
                patch("backend.worker_memory._darwin_sampler") as native:
            child = SimpleNamespace(pid=123)
            native.return_value.return_value = 5000
            self.assertEqual(worker_sample(child, 1), 5000)
            native.return_value.assert_called_once_with(child.pid)
            native.side_effect = OSError()
            self.assertIsNone(worker_sample(child, 1))

    @skipUnless(sys.platform == "darwin", "macOS child resource sample")
    def test_measure_our_own_worker(self):
        with subprocess.Popen([sys.executable, "-B", "-c",
                               "import sys; buf=bytearray(8388608); print('ready',flush=True); sys.stdin.read()"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                self.assertEqual(child.stdout.readline(), b"ready\n")
                with patch("backend.worker_memory.subprocess.run", side_effect=PermissionError):
                    self.assertGreater(worker_sample(child, 1), 8192)
            finally:
                child.communicate(timeout=5)

    @skipUnless(sys.platform == "darwin", "macOS parser guard")
    def test_reject_missing_nonpositive_and_large_native_samples(self):
        spec = FileSpec(project_id="p", dataset_id="d", filename="test.csv", columns=(Column(name="a"),))
        for sample, reason in ((None, "memory_guard_unavailable"), (0, "memory_guard_unavailable"),
                               (512*1024 + 1, "resource_limit")):
            with self.subTest(sample=sample), \
                    patch("backend.worker_memory.subprocess.run", side_effect=PermissionError), \
                    patch("backend.worker_memory._darwin_sampler") as native:
                native.return_value.return_value = sample
                with self.assertRaisesRegex(ParseFailure, reason):
                    parse_file(b"a\nvalue\n", spec, ParseSettings(enabled=True))

    def test_supervised_preview_keeps_native_limit_and_falls_back_on_missing_sample(self):
        from backend.worker_memory import preview_sample
        with patch("backend.worker_memory.sys.platform", "darwin"), \
                patch("backend.worker_memory._darwin_sampler") as native, \
                patch("backend.worker_memory.worker_sample") as fallback:
            child = SimpleNamespace(pid=345)
            for value in (0, 65536, 512*1024+1):
                native.return_value.return_value = value
                self.assertEqual(preview_sample(child), value)
            fallback.assert_not_called()
            native.return_value.return_value = None
            fallback.return_value = None
            self.assertIsNone(preview_sample(child))
            fallback.assert_called_once_with(child, 2)
