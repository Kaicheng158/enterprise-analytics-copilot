"""Local journal tests. No model credential, real transport or Studio profile."""
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from backend.local_tables.live_budget import StudioBudget, create
from backend.local_tables.reader import Stop


def key(number):
    return f"{number:064x}"


def plan():
    return dict(plan=dict(task="rank", metric="units", by="product", order="desc",
                          drivers=True, decision=False, checks=["margin", "growth"]),
                input_tokens=200, output_tokens=100, latency_ms=30)


def crash(path, profile):
    StudioBudget(path, profile).run(key(1), lambda: os._exit(53))


class StudioBudgetTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.profile = root / "profile"
        self.profile.mkdir(mode=0o700)
        self.path = root / "budget" / "journal"
        self.expires = int(time.time()) + 3600

    def issue(self):
        create(self.path, self.profile, self.expires, owner=key(86))

    def open(self, synthetic=False):
        return StudioBudget(self.path, self.profile, synthetic=synthetic)

    def test_off_missing_duplicate_mismatch_expiry_and_permissions(self):
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.open().run(key(1), self.fail)
        self.assertFalse(self.path.exists())
        with self.assertRaisesRegex(Stop, "^live_off$"):
            create(self.path, self.profile, 0, owner=key(86))
        self.issue()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.open().run(key(1), plan)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.issue()
        self.assertEqual(self.open().remaining(), 7)
        other = self.profile.with_name("other")
        other.mkdir(mode=0o700)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            StudioBudget(self.path, other).run(key(1), self.fail)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.open().run("not a digest", self.fail)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.open(synthetic=1)
        with patch("backend.local_tables.live_budget.time.time", return_value=self.expires):
            with self.assertRaisesRegex(Stop, "^live_off$"):
                self.open().run(key(1), self.fail)
        self.path.chmod(0o644)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.open().remaining()

    def test_counts_reopen_both_pools_and_cache_after_exhaustion(self):
        self.issue()
        for synthetic, capacity in ((True, 2), (False, 8)):
            for i in range(capacity):
                self.assertEqual(self.open(synthetic).remaining(), capacity - i)
                self.assertEqual(self.open(synthetic).run(key(i), plan), plan())
            self.assertEqual(self.open(synthetic).remaining(), 0)
            with self.assertRaisesRegex(Stop, "^live_quota$"):
                self.open(synthetic).run(key(99), self.fail)
            self.assertEqual(self.open(synthetic).run(key(0), self.fail), plan())
        self.assertEqual(self.open(True).remaining(), 0)
        self.assertEqual(self.open().remaining(), 0)

    def test_concurrent_replay_and_last_slot_contention(self):
        self.issue()
        calls = []

        def slow():
            calls.append(1)
            time.sleep(.02)
            return plan()

        def attempt(i):
            try:
                return self.open(True).run(key(i), slow)
            except Stop as e:
                return str(e)

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(list(pool.map(attempt, [0] * 8)), [plan()] * 8)
            self.assertEqual(len(calls), 1)
            results = list(pool.map(attempt, range(1, 9)))
        self.assertEqual(results.count(plan()), 1)
        self.assertEqual(results.count("live_quota"), 7)
        self.assertEqual(len(calls), 2)

    def assert_blocked(self):
        sent = []

        def should_not_run():
            sent.append(1)
            return plan()

        for synthetic in (False, True):
            with self.assertRaisesRegex(Stop, "^live_review$"):
                self.open(synthetic).remaining()
            for i in (1, 2):
                with self.assertRaisesRegex(Stop, "^live_review$"):
                    self.open(synthetic).run(key(i), should_not_run)
        self.assertEqual(sent, [])

    def test_unknown_transport_blocks_both_pools_after_restart(self):
        self.issue()
        calls = []

        def unknown():
            calls.append(1)
            raise TimeoutError("sensitive data")

        with self.assertRaisesRegex(Stop, "^live_review$"):
            self.open().run(key(1), unknown)
        self.assert_blocked()
        self.assertEqual(calls, [1])
        self.assertNotIn(b"sensitive data", self.path.read_bytes())

    def test_process_dies_after_reservation(self):
        self.issue()
        child = multiprocessing.get_context("fork").Process(target=crash, args=(self.path, self.profile))
        child.start()
        child.join(timeout=10)
        if child.is_alive():
            child.terminate()
            child.join()
        self.assertEqual(child.exitcode, 53)
        self.assert_blocked()

    def test_reject_unexpected_raw_content_before_write(self):
        self.issue()
        result = plan()
        result["plan"]["checks"].append("sensitive data")
        with self.assertRaisesRegex(Stop, "^live_review$"):
            self.open().run(key(1), lambda: result)
        self.assertNotIn(b"sensitive data", self.path.read_bytes())
        self.assert_blocked()

    def test_integrity_failure_blocks_replay(self):
        self.issue()
        self.open().run(key(1), plan)
        original = self.path.read_bytes()
        self.path.write_bytes(original.replace(b'"rank"', b'"test"'))
        self.assert_blocked()
        self.path.write_bytes(original[:-1])
        self.assert_blocked()
