"""Synthetic quota checks, no real credentials, account, PostgreSQL or network."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import multiprocessing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from backend.local_tables.hybrid_budget import HybridBudget, create
from backend.local_tables.reader import Stop


def digest(n):
    return f"{n:064x}"


def sample():
    return dict(plan=dict(task="compare", metric="sales", by="item", order="high",
                          drivers=False, decision=False, checks=[]),
                input_tokens=100, output_tokens=20, latency_ms=80)


def crash(path, profile):
    HybridBudget(path, profile, digest(1)).run(digest(2), lambda: os._exit(41))


def clock(date):
    instant = datetime.fromisoformat(date).replace(tzinfo=ZoneInfo("Australia/Melbourne"))
    return patch("backend.local_tables.hybrid_budget.time.time", return_value=instant.timestamp())


class HybridBudgetTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.profile = self.root / "instance"
        self.profile.mkdir(mode=0o700)
        self.path = self.root / "private" / "usage.sqlite"
        self.end = int(time.time()) + 7*86400

    def grant(self, daily=20, total=50):
        create(self.path, self.profile, expires=self.end, daily=daily, total=total)

    def budget(self, user=1, byok=False):
        return HybridBudget(self.path, self.profile, digest(user), byok=byok)

    def test_provisioning_is_explicit_private_bound_and_not_repeatable(self):
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.budget().run(digest(1), self.fail)
        self.assertFalse(self.path.exists())
        for limits in ((51, 300), (50, 300), (0, 300), (0, False)):
            with self.assertRaisesRegex(Stop, "^live_off$"):
                self.grant(*limits)
        self.grant(20, 50)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.grant()
        other = self.root / "other"
        other.mkdir(mode=0o700)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            HybridBudget(self.path, other, digest(1)).remaining()
        with patch("backend.local_tables.hybrid_budget.time.time", return_value=self.end):
            with self.assertRaisesRegex(Stop, "^live_off$"):
                self.budget().run(digest(1), self.fail)
            self.assertIsNone(self.budget(byok=True).remaining())
        self.path.chmod(0o644)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.budget().remaining()

    def test_account_limit_is_global_to_user_and_replay_is_free(self):
        self.grant()
        for i in range(5):
            self.assertEqual(self.budget().remaining(), 5-i)
            self.assertEqual(self.budget().run(digest(i), sample), sample())
        self.assertEqual(self.budget().remaining(), 0)
        with self.assertRaisesRegex(Stop, "^live_quota$"):
            self.budget().run(digest(6), self.fail)
        self.assertEqual(self.budget().run(digest(1), self.fail), sample())
        self.assertEqual(self.budget(2).remaining(), 5)
        self.budget(2).run(digest(1), sample)
        self.assertEqual(self.budget(2).remaining(), 4)
        self.assertIsNone(self.budget(byok=True).remaining())
        self.budget(byok=True).run(digest(1), sample)
        self.assertEqual(self.budget().remaining(), 0)

    def test_melbourne_midnight_on_daylight_saving_transition(self):
        with clock("2026-10-03T23:59:59"):
            self.end = int(time.time()) + 172800
            self.grant()
            for i in range(5):
                self.budget().run(digest(i), sample)
        with clock("2026-10-04T00:00:00"):
            self.assertEqual(self.budget().remaining(), 5)
            self.budget().run(digest(0), self.fail)  # yesterday's receipt
            self.assertEqual(self.budget().remaining(), 5)
            self.budget().run(digest(5), sample)
        with clock("2026-10-04T23:59:59"):
            self.assertEqual(self.budget().remaining(), 4)
        with clock("2026-10-05T00:00:00"):
            self.assertEqual(self.budget().remaining(), 5)

    def test_site_daily_and_total_caps_reset_independently(self):
        with clock("2026-12-25T12:00:00"):
            self.end = int(time.time()) + 7*86400
            self.grant()
        for day, count in ((25, 20), (26, 20), (27, 10)):
            with clock(f"2026-12-{day}T12:00:00"):
                for i in range(count):
                    self.assertEqual(self.budget(i).remaining(), min(count-i, 5))
                    self.budget(i).run(digest(day), sample)
                with self.assertRaisesRegex(Stop, "^site_quota$"):
                    self.budget(99).run(digest(day), self.fail)
                self.budget(byok=True).run(digest(day), sample)
        with clock("2026-12-28T12:00:00"):
            with self.assertRaisesRegex(Stop, "^site_quota$"):
                self.budget().remaining()
            self.assertEqual(self.budget().run(digest(25), self.fail), sample())

    def test_byok_only_and_known_refusals_are_terminal(self):
        create(self.path, self.profile, expires=0, daily=0, total=0)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.budget().remaining()
        for i, code in enumerate(("live_key", "live_provider")):
            def reject():
                raise Stop(code)
            for fn in (reject, self.fail):
                with self.assertRaisesRegex(Stop, "^" + code + "$"):
                    self.budget(byok=True).run(digest(i), fn)
        self.assertEqual(self.budget(byok=True).run(digest(3), sample), sample())

    def test_concurrent_same_key_and_last_slot(self):
        self.grant()
        for i in range(4):
            self.budget().run(digest(i), sample)
        started, resume = Event(), Event()

        def hold():
            started.set()
            self.assertTrue(resume.wait(10))
            return sample()

        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(self.budget().run, digest(4), hold)
            try:
                self.assertTrue(started.wait(5))
                with self.assertRaisesRegex(Stop, "^live_busy$"):
                    self.budget().run(digest(4), self.fail)
                with self.assertRaisesRegex(Stop, "^live_quota$"):
                    self.budget().run(digest(5), self.fail)
                self.budget(2).run(digest(4), sample)
            finally:
                resume.set()
            self.assertEqual(future.result(), sample())
        self.assertEqual(self.budget().run(digest(4), self.fail), sample())

    def test_restart_after_interrupted_request_keeps_reservation(self):
        self.grant()
        child = multiprocessing.get_context("fork").Process(target=crash, args=(self.path, self.profile))
        child.start()
        child.join(10)
        if child.is_alive():
            child.terminate()
            child.join()
        self.assertEqual(child.exitcode, 41)
        self.assertEqual(self.budget().remaining(), 4)
        with patch("backend.local_tables.hybrid_budget.time.time", return_value=time.time()+120):
            with self.assertRaisesRegex(Stop, "^live_review$"):
                self.budget().run(digest(2), self.fail)

    def test_recheck_rejects_without_charge_unknown_never_retried(self):
        self.grant()
        calls = []

        def reject():
            raise Stop("live_off")

        def timeout():
            calls.append(1)
            raise TimeoutError("sensitive content")

        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.budget().run(digest(1), self.fail, before=reject)
        self.assertEqual(self.budget().remaining(), 5)
        for _ in range(2):
            with self.assertRaisesRegex(Stop, "^live_review$"):
                self.budget().run(digest(1), timeout)
        self.assertEqual(calls, [1])
        with self.assertRaisesRegex(Stop, "^live_review$"):
            self.budget().run(digest(2), lambda: dict(sample(), content="sensitive content"))
        self.assertEqual(self.budget().remaining(), 3)
        self.assertNotIn(b"sensitive content", self.path.read_bytes())

    def test_damaged_or_unavailable_state_does_not_bootstrap(self):
        self.grant()
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE attempts")
        db.close()
        with self.assertRaisesRegex(Stop, "^live_review$"):
            self.budget().run(digest(1), self.fail)
        with self.assertRaisesRegex(Stop, "^live_off$"):
            self.grant()
