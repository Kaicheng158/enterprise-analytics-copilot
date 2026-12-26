"""Deterministic catalog-to-analysis handoff. No database or user profile."""

import asyncio
import fcntl
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException

from backend.local_tables import routes


class Blob:
    async def stream(self):
        yield b"synthetic"


class HandoffTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project, self.uid = uuid4(), uuid4()
        self.folder = self.root/"tables"/self.uid.hex
        app = FastAPI()
        user = SimpleNamespace(user_id=uuid4(),session_id=uuid4())
        ds = SimpleNamespace(get_project=lambda *_:SimpleNamespace(authorization_version=1))
        with patch("backend.product_facade.studio_profile.profile_port",return_value=8846):
            routes.mount(app,ds,"test",lambda *_:user,lambda *_:user,SimpleNamespace(root=self.root))
        self.addCleanup(app.router.on_shutdown[-1])
        self.api = {r.name:r.endpoint for r in app.routes}
        self.calls = []
        self.written, self.release, self.ready = Event(),Event(),Event()
        worker = patch.object(routes,"process",side_effect=self.work)
        worker.start()
        self.addCleanup(worker.stop)
        self.addCleanup(self.release.set)
        asyncio.run(self.api["stage"](self.project,self.uid,"xlsx",Blob()))
        self.assertTrue(self.written.wait(5))

    def work(self,folder):
        self.calls.append(folder)
        if len(self.calls)==1:
            routes.write(folder/"progress",dict(stage="choose",sheets=["one"]))
            self.written.set()
            self.release.wait(10)
        else:
            routes.write(folder/"progress",dict(stage="ready",basis=routes.BASIS))
            self.ready.set()

    def state(self):
        return self.api["get"](self.project,self.uid)

    def select(self):
        return self.api["select"](self.project,self.uid,routes.Selection(indexes=[0]))

    def drained(self):
        self.release.set()
        # The single worker drains in order. Synchronize without sleeps.
        from inspect import getclosurevars
        launch = getclosurevars(self.api["stage"]).nonlocals["launch"]
        executor = getclosurevars(launch).nonlocals["pool"]
        executor.submit(lambda:None).result(timeout=5)

    def test_no_acknowledged_selection_lost(self):
        early = self.state()["stage"]
        if early=="choose":
            self.assertTrue(self.select()["started"])
            self.drained()
        else:
            self.assertEqual(early,"queued")
            with self.assertRaises(HTTPException) as refusal:
                self.select()
            self.assertEqual(refusal.exception.status_code,409)
            self.assertFalse((self.folder/"selection").exists())
            self.drained()
            self.assertEqual(self.state()["stage"],"choose")
            self.assertTrue(self.select()["started"])
        self.assertTrue(self.ready.wait(2))
        self.assertEqual(self.state()["stage"],"ready")
        self.assertEqual(len(self.calls),2)
        with self.assertRaises(HTTPException):
            self.select()

    def test_orphan_lock_and_saved_selection(self):
        self.drained()
        with (self.folder/"lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            self.assertEqual(self.state()["stage"],"queued")
        self.assertEqual(self.state()["stage"],"choose")
        routes.write(self.folder/"selection",[0])
        self.assertEqual(self.state().get("reason"),"interrupted")
        self.api["retry"](self.project,self.uid)
        self.assertTrue(self.ready.wait(2))
        self.assertEqual(len(self.calls),2)

    def test_retry_accepts_only_finished_import_failures_and_preserves_choices(self):
        self.drained()
        routes.write(self.folder/"selection", [0])
        answer = {"ticket": "a"*64, "duplicates": "keep"}
        routes.write(self.folder/"decision", answer)
        for stage, reason in (("failed", "format"), ("failed", "basis"), ("ready", "resource")):
            routes.write(self.folder/"progress", dict(stage=stage, reason=reason, basis=routes.BASIS))
            with self.assertRaises(HTTPException) as refusal:
                self.api["retry"](self.project, self.uid)
            self.assertEqual(refusal.exception.status_code, 409)
        for count, reason in enumerate(("interrupted", "resource", "import_timeout", "import_memory",
                                        "import_monitor", "import_output"), start=2):
            routes.write(self.folder/"progress", dict(stage="failed", reason=reason))
            self.assertTrue(self.api["retry"](self.project, self.uid)["started"])
            self.drained()
            self.assertEqual(len(self.calls), count)
            self.assertEqual(self.state()["stage"], "ready")
            self.assertEqual(routes.load(self.folder/"decision"), answer)
            self.assertEqual(routes.load(self.folder/"selection"), [0])
