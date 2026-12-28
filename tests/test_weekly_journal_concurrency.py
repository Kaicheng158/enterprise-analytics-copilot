"""Real ASGI command and worker interleaving, without an external database.

Only the transaction boundary is replaced here. PostgreSQL locks and session
checks are covered separately in the isolated login rehearsal.
"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore
import time
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import Cookie, FastAPI, Header, HTTPException

from backend.local_tables import weekly_journal as journal, weekly_routes as weekly, weekly_store as store
from backend.local_tables.weekly_journal_routes import mount_journal
from scripts.studio_preview import sample_files
from scripts.verify_weekly import CHOICE


class CommandIsolation(IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="eac-studio-tables-")
        self.addCleanup(folder.cleanup)
        self.profile = SimpleNamespace(root=Path(folder.name).resolve(), signing=uuid4().hex)
        self.project, self.version = uuid4(), uuid4().hex
        self.app = FastAPI()
        self.app.state.weekly_examples = True
        self.slot = BoundedSemaphore(1)
        self.doc = (self.version, int(time.time())+600,
                    dict(baseline=dict(rule="unused"), reports=[], records=[{"private": "old"}]))

        def writer(token, header):
            if token != "owner" or header != "csrf":
                raise HTTPException(403)
            return "user"

        def authorize(project, token, header, write_access):
            self.assertTrue(write_access)
            self.assertEqual(project, self.project)
            writer(token, header)
            return "scope"

        def transact(profile, user, project, expected, change, *, binding, csrf):
            self.assertEqual((user, project, binding, csrf), ("user", self.project, "scope", "csrf"))
            conn = Mock()
            conn.execute.return_value.rowcount = 1
            self.doc = store._save(conn, profile, (project, user), binding, self.doc,
                                   expected, change, int(time.time()))
            return self.doc

        self.enterContext(patch.object(store, "transact", side_effect=transact))
        mount_journal(self.app, "/{project_id}", self.profile, authorize, writer,
                      Cookie(alias="session"), Header(alias="csrf"), self.slot)

    async def post(self, op, body, *, csrf=b"csrf", during=None, options=None):
        headers = [(b"cookie", b"session=owner"), (b"csrf", csrf)]
        if options is None:
            headers.append((b"content-type", b"application/json"))
            body = json.dumps(body).encode()
        else:
            headers += [(b"content-type", b"application/octet-stream"), (b"x-weekly", json.dumps(options).encode()),
                        (b"x-retain", journal.RETENTION.encode())]
        scope = dict(type="http", method="POST", path=f"/{self.project}/weekly-journal/{op}",
                     headers=headers, query_string=b"")
        messages = []

        async def receive():
            if during:
                await during()
            return dict(type="http.request", body=body, more_body=False)

        async def send(message):
            messages.append(message)

        await self.app(scope, receive, send)
        return messages[0]["status"], json.loads(messages[1]["body"])

    async def test_worker_cannot_block_withdrawal_but_commands_are_bounded_and_authorized(self):
        async def check_limit():
            self.assertEqual(await self.post("load", {}), (503, {"detail": "weekly_busy"}))

        with self.slot:
            self.assertEqual((await self.post("load", {}, during=check_limit))[0], 200)
            args = dict(confirmed=True, version=self.version)
            self.assertEqual((await self.post("erase", args, csrf=b"wrong"))[0], 403)
            self.assertEqual((await self.post("erase", dict(args, confirmed=False)))[0], 422)
            self.assertEqual((await self.post("erase", dict(args, version=uuid4().hex)))[0], 409)
            self.assertEqual((await self.post("forget-actions", args))[0], 200)
            self.assertEqual(self.doc[2]["records"], [])
            self.assertEqual((await self.post("erase", args))[0], 409)
            self.assertEqual((await self.post("erase", dict(args, version=self.doc[0])))[0], 200)
            self.assertEqual(self.doc, store.EMPTY)
            self.assertEqual((await self.post("next/csv", {}))[0], 503)

    async def test_deleting_during_legacy_save_cannot_recreate_the_journal(self):
        data = sample_files()[0]
        until = int(time.time()) + 600
        ticket = weekly.sign(self.profile, "scope", "scope", "owner", "csv", sha256(data).hexdigest(), until)
        options = dict(CHOICE, ticket=ticket, until=until, confirmed=True)
        report = await weekly.report(self.profile, "scope", "owner", data, "csv", "check", options, until)
        options["receipt"] = report["receipt"]

        async def withdraw():
            status, _ = await self.post("erase", dict(confirmed=True, version=self.version))
            self.assertEqual(status, 200)

        response = await self.post("save/csv", data, options=options, during=withdraw)
        self.assertEqual(response, (409, {"detail": "weekly_changed"}))
        self.assertEqual(self.doc, store.EMPTY)
