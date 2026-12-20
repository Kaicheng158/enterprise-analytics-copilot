"""Disposable PostgreSQL checks. No real profiles or credentials."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import secrets
from threading import Event
import time
import unittest
from unittest.mock import patch

from backend.auth.models import AuthServiceError, LoginRequest
from backend.auth.recovery import enable_schema
from backend.auth.service import LocalAuthService
from backend.local_auth_app import create_local_auth_app
from tests.db import test_local_auth as fixture


class RecoveryTests(unittest.TestCase):
    connections = fixture.LocalAuthDatabaseTests.connections
    cleanup_database = classmethod(fixture.LocalAuthDatabaseTests.cleanup_database.__func__)

    @classmethod
    def setUpClass(cls):
        fixture.LocalAuthDatabaseTests.setUpClass.__func__(cls)
        with cls.connections(cls) as conn, conn.transaction():
            enable_schema(conn)

    def setUp(self):
        fixture.LocalAuthDatabaseTests.setUp(self)
        self.old = self.client
        self.identity = fixture.LocalAuthDatabaseTests.registration()
        self.account = self.identity["account"]
        self.secret = self.identity["password"]
        self.next_value = secrets.token_urlsafe(24)
        self.manage_url = "/auth-api/recovery/manage"
        self.reset_url = "/auth-api/recovery/reset"
        existing = self.old.post("/auth-api/register", payload=self.identity)
        self.uid = existing.json()["user"]["user_id"]
        self.csrf = existing.json()["csrf_token"]
        self.settings = self.settings.model_copy(update=dict(offline_recovery=True))
        self.restart()
        self.client.cookie = self.old.cookie

    def restart(self):
        self.service = LocalAuthService(
            self.store, settings=self.settings, passwords=self.service._passwords, clock=self.clock
        )
        self.app = create_local_auth_app(service=self.service, settings=self.settings)
        self.client = fixture.AsgiClient(self.app)

    def manage(self, action="issue", current=None):
        return self.client.post(
            self.manage_url,
            headers={"X-CSRF-Token": self.csrf},
            payload=dict(current_password=current or self.secret, action=action),
        )

    def issue(self):
        result = self.manage()
        self.assertEqual(result.status_code, 200)
        return result.json()["code"]

    def reset(self, code, account=None, value=None):
        return fixture.AsgiClient(self.app).post(
            self.reset_url,
            payload=dict(
                account=account or self.account, code=code, new_password=value or self.next_value
            ),
        )

    def login(self, value):
        return self.client.post("/auth-api/login", payload=dict(account=self.account, password=value))

    def test_old_account_and_old_surface(self):
        self.assertEqual(self.old.get("/auth-api/config").json()["recovery"], "hold")
        self.assertEqual(self.old.post(self.reset_url, payload={}).status_code, 405)
        self.assertEqual(self.client.get("/auth-api/config").json()["recovery"], "saved-code-v1")
        token = self.issue()
        self.restart()
        self.assertEqual(self.reset(token).status_code, 200)
        self.assertEqual(self.login(self.next_value).json()["user"]["user_id"], self.uid)

    def test_new_account(self):
        visitor = fixture.AsgiClient(self.app)
        who = fixture.LocalAuthDatabaseTests.registration("independent@example.org")
        self.csrf = visitor.post("/auth-api/register", payload=who).json()["csrf_token"]
        self.client = visitor
        token = self.issue()
        self.assertEqual(self.reset(token).status_code, 400)
        self.assertEqual(self.reset(token, who["account"]).status_code, 200)

    def test_login_and_password_required(self):
        data = dict(action="issue", current_password=self.secret)
        self.assertEqual(
            fixture.AsgiClient(self.app)
            .post(self.manage_url, payload=data, headers={"X-CSRF-Token": self.csrf})
            .status_code,
            401,
        )
        self.assertEqual(self.client.post(self.manage_url, payload=data).status_code, 403)
        self.assertEqual(
            self.client.post(
                self.manage_url, payload={"action": "issue"}, headers={"X-CSRF-Token": self.csrf}
            ).status_code,
            422,
        )
        self.assertEqual(self.manage(current="incorrect").status_code, 401)
        self.assertEqual(self.manage("revoke", "incorrect").status_code, 401)

    def test_origin_and_safe_errors(self):
        for path in (self.manage_url, self.reset_url):
            self.assertEqual(self.client.post(path, payload={}, include_origin=False).status_code, 403)
            self.assertEqual(
                self.client.post(
                    path, payload={}, headers={"Origin": "https://other.invalid"}
                ).status_code,
                403,
            )
            response = self.client.post(path, payload={self.next_value: self.secret})
            self.assertEqual(response.status_code, 422)
            self.assertNotIn(self.next_value, response.text)
            self.assertNotIn(self.secret, response.text)

    def test_no_enumeration_or_extra_authority(self):
        other = "missing@example.net"
        for account in (self.account, other):
            r = self.reset("bad", account)
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()["detail"]["code"], "auth_recovery_invalid")
        self.issue()
        self.assertEqual(self.reset("bad").text, self.reset("bad", other).text)

    def test_budget_concurrent_and_persistent(self):
        with ThreadPoolExecutor(6) as pool:
            result = list(pool.map(lambda _: self.reset("bad").status_code, range(6)))
        self.assertEqual(sorted(result), [400] * 3 + [429] * 3)
        self.restart()
        self.assertEqual(self.reset("bad").status_code, 429)
        self.clock.value += timedelta(seconds=60)
        self.assertEqual(self.reset("bad").status_code, 400)

    def test_issue_budget(self):
        for _ in range(3):
            self.assertEqual(self.manage(current="incorrect").status_code, 401)
        self.assertEqual(self.manage().status_code, 429)

    def test_rotate_revoke(self):
        a, b = self.issue(), self.issue()
        self.assertEqual(self.reset(a).status_code, 400)
        self.assertEqual(self.manage("revoke").json(), {"revoked": True})
        self.assertEqual(self.reset(b).status_code, 400)

    def test_reject_same_and_replay(self):
        code = self.issue()
        self.assertEqual(self.reset(code, value=self.secret).status_code, 422)
        result = self.reset(code)
        self.assertEqual(result.status_code, 200)
        self.assertNotIn("set-cookie", result.headers)
        self.assertEqual(self.reset(code).status_code, 400)
        self.clock.value += timedelta(seconds=61)
        self.assertEqual(
            self.reset(result.json()["code"], value=secrets.token_urlsafe(18)).status_code, 200
        )

    def test_expiry_exactly(self):
        code = self.issue()
        self.clock.value += timedelta(days=30)
        self.assertEqual(self.reset(code).status_code, 400)

    def test_expire_during_session_lock(self):
        code = self.issue()
        with ThreadPoolExecutor(1) as pool:
            with self.connections() as cx, cx.transaction():
                cx.execute("SELECT session_id FROM product_auth.sessions FOR UPDATE")
                pending = pool.submit(self.reset, code)
                for _ in range(150):
                    # Refresh this transaction's view of backends created by the worker.
                    cx.execute("SELECT pg_stat_clear_snapshot()")
                    if cx.execute(
                        """SELECT EXISTS(SELECT 1 FROM pg_stat_activity
                        WHERE datname=current_database() AND pg_backend_pid()=ANY(pg_blocking_pids(pid)))"""
                    ).fetchone()[0]:
                        break
                    time.sleep(0.02)
                else:
                    self.fail("did not observe database wait")
                self.clock.value += timedelta(days=30)
            self.assertEqual(pending.result(timeout=10).status_code, 400)
        self.assertEqual(self.login(self.secret).status_code, 200)

    def test_one_winner(self):
        code = self.issue()
        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(lambda _: self.reset(code).status_code, range(3)))
        self.assertEqual(sorted(results), [200, 400, 400])

    def test_atomic_rollback(self):
        code = self.issue()
        with patch.object(
            self.service.codes, "replace", side_effect=AuthServiceError("auth_storage_unavailable")
        ):
            self.assertEqual(self.reset(code).status_code, 503)
        self.assertEqual(self.client.get("/auth-api/my-workspace").status_code, 200)
        self.assertEqual(self.login(self.secret).status_code, 200)
        self.assertEqual(self.reset(code).status_code, 200)

    def test_stale_password_cannot_create_session(self):
        code = self.issue()
        entered, release = Event(), Event()
        original = self.store.create_session

        def delayed(**kw):
            entered.set()
            self.assertTrue(release.wait(10))
            return original(**kw)

        with patch.object(self.store, "create_session", delayed), ThreadPoolExecutor(1) as pool:
            req = LoginRequest(account=self.account, password=self.secret)
            future = pool.submit(self.service.login, req, client_address="127.0.0.1")
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.reset(code).status_code, 200)
            finally:
                release.set()
            with self.assertRaises(AuthServiceError):
                future.result(timeout=10)
        with self.connections() as cx:
            self.assertEqual(
                cx.execute("SELECT count(*) FROM product_auth.sessions WHERE state='active'").fetchone()[
                    0
                ],
                0,
            )

    def test_all_sessions_and_wrong_password(self):
        code = self.issue()
        self.assertEqual(self.login(self.secret).status_code, 200)
        self.assertEqual(self.reset(code).status_code, 200)
        for c in (self.client, self.old):
            self.assertEqual(c.get("/auth-api/my-workspace").status_code, 401)
        self.assertEqual(self.login(self.secret).status_code, 401)
        self.assertEqual(self.login(self.next_value).status_code, 200)

    def test_secret_storage(self):
        reply = self.manage()
        self.assertIn("no-store", reply.headers["cache-control"])
        code = reply.json()["code"]
        self.assertEqual(len(code), 32)
        with self.connections() as cx:
            digest = cx.execute("SELECT digest FROM product_auth.saved_codes_v1").fetchone()[0]
            self.assertTrue(len(digest) == 64 and code not in digest)
            self.assertFalse(
                cx.execute(
                    "SELECT has_table_privilege('public','product_auth.saved_codes_v1','SELECT')"
                ).fetchone()[0]
            )
        self.assertNotIn(code, self.client.get("/auth-api/session").text)
