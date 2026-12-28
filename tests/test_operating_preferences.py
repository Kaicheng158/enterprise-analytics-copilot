"""Local ASGI checks of project-scoped defaults. Synthetic auth and database rows only."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import Cookie, FastAPI, Header, HTTPException

from backend.local_tables import operating_preferences as prefs


RULES = dict(basis="gross", currency="AUD", zone="UTC", age=60, cycle=30)


class OperatingPreferences(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory(prefix="eac-studio-tables-"))
        self.root = Path(folder).resolve()
        self.profile = SimpleNamespace(root=self.root, origin="http://127.0.0.1:18856",
                                       signing=uuid4().hex, connections=lambda: nullcontext(self))
        self.now, self.grant, self.edit, self.active = 1700000000, 1, 1000, True
        self.transaction = lambda: self.lock
        self.lock = Lock()
        self.owner, self.other, self.project = uuid4(), uuid4(), uuid4()
        self.sessions = {"one": self.owner, "two": self.owner, "other": self.other}
        self.locked = None
        self.app = self.mount()

    def mount(self):
        app = FastAPI()
        app.state.enterprise_demo = True

        def writer(token, header):
            if token not in self.sessions or header != "synthetic":
                raise HTTPException(403)
            return SimpleNamespace(user_id=self.sessions[token], session_id=token)

        def authorize(project, token, header, write):
            self.assertIs(write, True)
            user = writer(token, header)
            if user.user_id != self.owner:
                raise HTTPException(404)
            scope = f"{self.grant}/{project}/{user.user_id}/workspace/weekly/{self.edit}"
            return sha256(scope.encode()).hexdigest()

        prefs.mount_preferences(app, "/projects/{project_id}/tables", self.profile, authorize, writer,
                                Cookie(default=None, alias="session"), Header(default=None, alias="X-CSRF-Token"))
        return app

    def execute(self, sql, args=()):
        # Exercise the actual store._scope path, including the CSRF hash.
        self.assertTrue(self.lock.locked())
        row = None
        if "pg_advisory_xact_lock" in sql:
            self.locked = args[0]
        elif "s.csrf_token_hash" in sql:
            self.assertIsNotNone(self.locked)
            _, owner, session = args
            self.assertEqual(self.sessions[session], owner)
            row = (sha256(b"synthetic").hexdigest(), self.now + 10, self.grant, self.edit)
        elif "floor(extract" in sql:
            row = (self.now, self.active)
        else:
            self.assertTrue("SET LOCAL lock_timeout" in sql or "FROM product_auth.users" in sql)
        return SimpleNamespace(fetchone=lambda: row)

    def call(self, op="load", body=None, expected=200, *, project=None, token="one", csrf="synthetic"):
        async def run():
            path = f"/projects/{project or self.project}/tables/operating-settings/{op}"
            events = []

            async def receive():
                raw = body if type(body) is bytes else json.dumps({} if body is None else body).encode()
                return dict(type="http.request", body=raw, more_body=False)

            async def send(event):
                events.append(event)

            headers = [(b"content-type", b"application/json"), (b"cookie", f"session={token}".encode()),
                       (b"x-csrf-token", csrf.encode())]
            await self.app(dict(type="http", asgi={"version": "3.0"}, http_version="1.1",
                                method="POST", scheme="http", path=path, raw_path=path.encode(),
                                query_string=b"", headers=headers, server=("test", 80),
                                client=("test", 1)), receive, send)
            payload = json.loads(b"".join(event.get("body", b"") for event in events))
            self.assertIn(events[0]["status"], (expected,) if type(expected) is int else expected, payload)
            if events[0]["status"] == 200:
                self.assertIn(b"no-store", dict(events[0]["headers"])[b"cache-control"])
                self.assertEqual(payload.keys(), {"rules", "version", "expires"})
            return payload
        return asyncio.run(run())

    def save(self, version=None, **rules):
        return self.call("save", dict(version=version or self.call()["version"], confirmed=True,
                                      rules=dict(RULES, **rules)))

    def path(self):
        [path] = (self.root / "operating-settings").iterdir()
        return path

    def test_explicit_defaults_survive_restart_and_new_session_clear_does_not_rewind(self):
        initial = self.call()
        self.assertIsNone(initial["rules"])
        self.assertEqual(initial["expires"], 0)
        saved = self.save(initial["version"])
        self.assertEqual(saved["rules"], RULES)
        self.assertEqual(saved["expires"], self.now + prefs.store.TTL)
        self.app = self.mount()
        self.assertEqual(self.call(token="two"), saved)
        self.now += 100
        changed = self.save(saved["version"], basis="", currency="", cycle=7, age=180)
        self.assertEqual(changed["expires"], saved["expires"])
        self.assertEqual(changed["rules"]["basis"], "")
        self.assertEqual(changed["rules"]["currency"], "")
        self.assertNotEqual(changed["version"], saved["version"])
        self.call("clear", dict(version=saved["version"], confirmed=True), 409)
        self.assertEqual(self.call(), changed)
        clear = self.call("clear", dict(version=changed["version"], confirmed=True), token="two")
        self.assertIsNone(clear["rules"])
        self.assertEqual(self.call(), clear)
        self.assertNotIn("currency", self.path().read_text())
        for old in [initial, saved, changed]:
            self.call("save", dict(version=old["version"], confirmed=True, rules=RULES), 409)

    def test_only_owner_can_read_or_clear_and_expired_session_is_refused_under_lock(self):
        saved = self.save()
        for operation, payload in [("load", {}), ("clear", dict(version=saved["version"], confirmed=True))]:
            self.call(operation, payload, 404, token="other")
            self.call(operation, payload, 403, token="unknown")
            self.call(operation, payload, 403, csrf="wrong")
            self.active = False
            self.call(operation, payload, 403)
            self.active = True
        project = uuid4()
        self.assertIsNone(self.call(project=project)["rules"])
        self.call("clear", dict(version=saved["version"], confirmed=True), 409, project=project)
        self.assertEqual(self.call(), saved)

    def test_lab_gates_and_no_implicit_retention(self):
        self.app.state.enterprise_demo = False
        self.call(expected=404)
        self.profile.origin = "http://127.0.0.1:8846"
        self.app = self.mount()
        self.call(expected=404)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_input_allowlist_and_confirmation(self):
        version = self.call()["version"]
        data = dict(version=version, confirmed=True, rules=RULES)
        for changes in (dict(basis="guess"), dict(currency="usd"), dict(currency=None),
                        dict(zone="Australia/Melbourne"), dict(cycle=True), dict(age=60.0),
                        dict(age=13), dict(age=181), dict(cycle=6), dict(cycle=121), dict(file="private")):
            self.call("save", dict(data, rules=dict(RULES, **changes)), 422)
        for malformed in (dict(data, confirmed=False), dict(data, confirmed=1), dict(data, rules={}),
                          dict(data, version=""), dict(data, name="column"), b'{"x":2,"x":1}', b"[" * 8193):
            self.call("save", malformed, 422)
        self.call("clear", dict(version=version), 422)
        self.call("clear", data, 422)
        self.call("load", data, 422)
        self.assertIsNone(self.call()["rules"])
        self.assertEqual(list((self.root / "operating-settings").iterdir()), [])

    def test_rename_grant_change_and_expiry_forget_defaults_and_stale_tabs(self):
        for attr, increment in [("edit", 1), ("grant", 1), ("now", prefs.store.TTL)]:
            saved = self.save()
            setattr(self, attr, getattr(self, attr) + increment)
            self.call("save", dict(version=saved["version"], confirmed=True, rules=RULES), 409)
            self.assertIsNone(self.call()["rules"])
            self.assertNotIn("currency", self.path().read_text())

    def test_private_signed_file_rejects_tamper_copy_and_bad_mode(self):
        self.save()
        path = self.path()
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn(str(self.owner), str(path) + path.read_text())
        self.assertNotIn(str(self.project), str(path) + path.read_text())
        other = uuid4()
        self.call("save", dict(version=self.call(project=other)["version"], confirmed=True, rules=RULES),
                  project=other)
        [second] = set(path.parent.iterdir()) - {path}
        second.write_bytes(path.read_bytes())
        self.call(expected=409, project=other)
        path.chmod(0o644)
        self.call(expected=503)
        path.chmod(0o600)
        path.write_text(path.read_text().replace("AUD", "EUR"))
        self.call(expected=409)

    def test_concurrent_tabs_one_wins(self):
        version = self.call()["version"]

        def save(age):
            return self.call("save", dict(version=version, confirmed=True, rules=dict(RULES, age=age)),
                             (200, 409))

        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(save, (30, 90)))
        self.assertCountEqual(replies, [self.call(), {"detail": "operating_changed"}])

    def test_interrupted_save_preserves_previous_version(self):
        saved = self.save()
        with patch.object(prefs.os, "replace", side_effect=OSError):
            self.call("save", dict(version=saved["version"], confirmed=True, rules=dict(RULES, age=90)), 503)
        self.assertEqual(self.call(), saved)
        self.path()
