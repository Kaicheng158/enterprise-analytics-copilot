"""Concurrent accounting checks with disposable ledgers and a recording transport."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
from threading import Barrier, Event
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from backend.local_tables import live_studio
from backend.local_tables.model_access import public_report
from backend.local_tables.reader import Stop
from tests import test_hybrid_budget as ledger, test_model_access as sessions


def wave(n, operation):
    """Start all callers together. No ordering or latency assumption for admission."""
    gate = Barrier(n, timeout=15)

    def attempt(index):
        gate.wait()
        try:
            return operation(index)
        except Stop as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(attempt, range(n)))


class StudioPressureTests(TestCase):
    def scenario(self, case):
        case = case()
        self.addCleanup(case.doCleanups)
        case.setUp()
        return case

    def test_seven_day_contention_per_account_and_expiry(self):
        self.week(owners=1, daily=[5]*7, refusal="live_quota")

    def test_seven_day_contention_across_accounts_and_payers(self):
        self.week(owners=24, daily=[20, 20, 10, 0, 0, 0, 0], refusal="site_quota")

    def week(self, owners, daily, refusal):
        case = self.scenario(ledger.HybridBudgetTests)
        with ledger.clock("2026-11-01T00:00:00"):
            case.end = int(time.time()) + 7*86400
            case.grant()

        sent, expected = [], {}
        for day, cap in enumerate(daily, 1):
            date = f"2026-11-{day:02d}"
            if cap:
                expected[date] = cap
            with ledger.clock(date + "T00:00:00"):
                def run(i):
                    def send():
                        sent.append((day, i))
                        return ledger.sample()

                    response = case.budget(i % owners).run(ledger.digest(day*100+i), send)
                    self.assertEqual(response, ledger.sample())
                    return "ready"

                results = []
                for offset in range(0, owners, 8):
                    results.extend(wave(8, lambda i: run(offset+i)))
                self.assertEqual(Counter(results), Counter(["ready"]*cap + [refusal]*(len(results)-cap)))
                self.assertEqual(len(sent), sum(expected.values()))
                if owners > 1:
                    # Use an identical request ID for both sources of funding.
                    own = case.budget(0, byok=True)
                    self.assertEqual(own.run(ledger.digest(day*100), ledger.sample), ledger.sample())
                    self.assertEqual(own.run(ledger.digest(day*100), self.fail), ledger.sample())

        with ledger.clock("2026-11-08T00:00:00"):
            self.assertEqual(wave(8, lambda i: case.budget(i).run(ledger.digest(800+i), self.fail)),
                             ["live_off"]*8)
        with closing(sqlite3.connect(case.path)) as db:
            self.assertEqual(dict(db.execute("SELECT day,count(*) FROM attempts WHERE personal=0 GROUP BY day")),
                             expected)
            self.assertEqual(db.execute("SELECT count(*) FROM attempts WHERE personal=1").fetchone()[0],
                             7 if owners > 1 else 0)
            self.assertEqual(db.execute("SELECT DISTINCT state FROM attempts").fetchall(), [("ready",)])
            price, = db.execute("SELECT price FROM permit").fetchone()
            self.assertEqual(price, 10_000)
            self.assertLessEqual(len(sent)*price, 500_000)

    def test_unknown_during_contention_is_charged_once_and_never_resent(self):
        case = self.scenario(ledger.HybridBudgetTests)
        case.grant()
        entered, release = Event(), Event()
        sent = []

        def fail_once():
            sent.append(1)
            entered.set()
            if not release.wait(15):
                raise TimeoutError
            raise TimeoutError("private provider response")

        def duplicate(_):
            return case.budget().run(ledger.digest(1), self.fail)

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(case.budget().run, ledger.digest(1), fail_once)
            try:
                self.assertTrue(entered.wait(10))
                self.assertEqual(wave(7, duplicate), ["live_busy"]*7)
            finally:
                release.set()
            with self.assertRaisesRegex(Stop, "^live_review$"):
                future.result()
        self.assertEqual(wave(7, duplicate), ["live_review"]*7)
        with self.assertRaisesRegex(Stop, "^live_review$"):
            duplicate(0)
        self.assertEqual(sent, [1])
        self.assertEqual(case.budget().remaining(), 4)
        self.assertNotIn(b"private provider response", case.path.read_bytes())
        with closing(sqlite3.connect(case.path)) as db:
            self.assertEqual(db.execute("SELECT state,result FROM attempts").fetchall(), [("unknown", None)])

    def test_admission_blocks_the_ninth_account_and_a_second_session(self):
        case = self.scenario(sessions.ModelAccessTests)
        access = case.access
        accounts = [case.user] + [SimpleNamespace(user_id=uuid4(), session_id=uuid4()) for _ in range(8)]
        other = SimpleNamespace(user_id=case.user.user_id, session_id=uuid4())
        versions = {u.session_id: access.view(u)["version"] for u in [*accounts, other]}
        occupied, release = Barrier(9, timeout=15), Event()

        def enter(user):
            return access._admit(user, versions[user.session_id], "platform")

        def hold(user):
            with enter(user):
                occupied.wait()
                self.assertTrue(release.wait(15))

        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = [pool.submit(hold, user) for user in accounts[:8]]
            try:
                occupied.wait()
                for user in (other, accounts[-1]):
                    with self.assertRaises(HTTPException) as blocked, enter(user):
                        self.fail("Unexpected admission")
                    self.assertEqual((blocked.exception.status_code, blocked.exception.detail), (429, "live_busy"))
                with self.assertRaises(HTTPException) as blocked:
                    case.set_key()
                self.assertEqual((blocked.exception.status_code, blocked.exception.detail), (409, "live_busy"))
            finally:
                release.set()
            for job in jobs:
                job.result()
        with enter(accounts[-1]):
            self.assertEqual(access.inflight, {accounts[-1].user_id})
        self.assertFalse(access.inflight)
        self.assertFalse(case.requests)

    def test_logout_during_personal_call_does_not_rebill_or_change_payer(self):
        case = self.scenario(sessions.ModelAccessTests)
        saved = case.set_key()
        entered, release = Event(), Event()

        def pause(request, timeout):
            response = case.send(request, timeout)
            entered.set()
            self.assertTrue(release.wait(15))
            return response

        with patch.object(live_studio, "build_opener", return_value=SimpleNamespace(open=pause)), \
                ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(case.ask, saved)
            try:
                self.assertTrue(entered.wait(10))
                case.access.forget(case.user)
            finally:
                release.set()
            with self.assertRaises(HTTPException) as changed:
                future.result()
            self.assertEqual(changed.exception.detail, "live_changed")
        with self.assertRaises(HTTPException):
            case.ask(saved)
        case.user = SimpleNamespace(user_id=case.user.user_id, session_id=uuid4())
        replay = case.ask(case.set_key())
        self.assertEqual(len(case.requests), 1)
        replacement = case.own + "2"
        fresh = case.ask(case.set_key(replacement))
        self.assertEqual([r.get_header("Authorization") for r in case.requests],
                         ["Bearer " + case.own, "Bearer " + replacement])
        self.assertEqual(case.access.view(case.user)["platform"]["remaining"], 5)
        for key in (case.host, case.own, replacement):
            self.assertNotIn(key.encode(), case.path.read_bytes())
            for reply in (replay, fresh):
                self.assertNotIn(key, str(public_report(reply)))

    def test_writer_gate_is_bounded_and_released_for_transport(self):
        from backend.local_tables import hybrid_budget

        case = self.scenario(ledger.HybridBudgetTests)
        case.grant()
        first, other = case.budget(), case.budget(2)
        gate = hybrid_budget._WRITER
        with patch.object(hybrid_budget, "_WRITER") as blocked:
            blocked.acquire.return_value = False
            with self.assertRaisesRegex(Stop, "^live_busy$"):
                first.run(ledger.digest(77), self.fail)
            blocked.acquire.assert_called_once_with(timeout=8)
            blocked.release.assert_not_called()
        self.assertEqual(first.remaining(), 5)

        def send():
            self.assertFalse(gate.locked())
            self.assertEqual(other.remaining(), 5)
            return ledger.sample()

        self.assertEqual(first.run(ledger.digest(77), send), ledger.sample())
        self.assertEqual(first.remaining(), 4)
        self.assertFalse(gate.locked())


class StudioResponseTests(TestCase):
    """Simulate an access change while reading usage, without a server or a provider."""

    def setUp(self):
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock

        from fastapi import FastAPI

        from backend.local_tables import routes

        directory = TemporaryDirectory(prefix="eac-studio-tables-")
        self.addCleanup(directory.cleanup)
        profile = SimpleNamespace(root=Path(directory.name).resolve(), signing="synthetic")
        self.project, self.uid = uuid4(), uuid4()
        self.user = SimpleNamespace(user_id=uuid4(), session_id=uuid4())
        self.active = True

        def principal(token, header=None):
            if not self.active:
                raise HTTPException(401, "auth_required")
            return self.user

        app = FastAPI()
        self.hybrid = Mock(spec=["ask", "status"])
        self.hybrid.ask.return_value = dict(context={}, planning={"provider": "deepseek"})
        service = SimpleNamespace(get_project=lambda *_: SimpleNamespace(authorization_version=1))
        routes.mount(app, service, "cookie", principal, principal, profile, planner=None, hybrid=self.hybrid)
        for shutdown in app.router.on_shutdown:
            self.addCleanup(shutdown)
        self.endpoints = {r.name: r.endpoint for r in app.routes}
        self.body = routes.Question(text="Compare sales", live=True, funding="platform",
                                    access_version=ledger.digest(1))
        folder = profile.root / "tables" / self.uid.hex
        folder.mkdir(mode=0o700)
        owner = sha256(f"1/{self.project}/{self.user.user_id}/workspace".encode()).hexdigest()
        digest = ledger.digest(2)
        self.until = time.time() + 3600
        routes.write(folder / "meta", dict(owner=owner, digest=digest, until=self.until))
        routes.write(folder / "selection", [0])
        routes.write(folder / "report", dict(basis=routes.BASIS, sources=[dict(index=0)], digest=digest))
        checksum = sha256((folder / "report").read_bytes()).hexdigest()
        routes.write(folder / "progress", dict(stage="ready", basis=routes.BASIS, checksum=checksum))

    def test_get_stops_if_file_expires_during_status(self):
        from backend.local_tables import routes

        with patch.object(routes, "time") as clock:
            clock.time.return_value = self.until - 1

            def expire(user):
                clock.time.return_value = self.until
                return {"remaining": 5}

            self.hybrid.status.side_effect = expire
            with self.assertRaises(HTTPException) as denied:
                self.endpoints["get"](self.project, self.uid, "session")
        self.assertEqual(denied.exception.status_code, 404)
        self.hybrid.status.assert_called_once_with(self.user)
        self.hybrid.ask.assert_not_called()

    def test_ask_stops_if_session_is_revoked_during_status(self):
        def revoke(user):
            self.active = False
            return {"remaining": 4}

        self.hybrid.status.side_effect = revoke
        with self.assertRaises(HTTPException) as denied:
            self.endpoints["ask"](self.project, self.uid, self.body, "session", "csrf")
        self.assertEqual((denied.exception.status_code, denied.exception.detail), (401, "auth_required"))
        self.hybrid.status.assert_called_once_with(self.user)
        self.hybrid.ask.assert_called_once()
