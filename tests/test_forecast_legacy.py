"""Validate old signed-context shapes without exposing historical projection data."""

from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import outlook, requirements
from backend.local_tables.slides import snapshots
from tests.test_forecast_contract import HORIZON, ORDER, data, step, xml


class LegacyCoverageTests(TestCase):
    def test_dated_restatement(self):
        for extra in ("An exclusive procedure for forecast 2023-2024 is Zeta",
                      "Nothing but Omega in forecast 2023-2024"):
            with self.subTest(extra=extra), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as trace:
                report = step(data(),". ".join([HORIZON,extra,ORDER]))
                self.assertEqual(trace.call_count,0)
                self.assertNotIn(b"STUDIO     /     OUTLOOK",xml(report))
                self.assertIn(b"38.00",xml(report))

    def test_signed_upgrade_is_read_only(self):
        import asyncio
        from base64 import b64decode
        from io import BytesIO
        from pathlib import Path
        from secrets import token_hex
        from tempfile import TemporaryDirectory
        from time import sleep
        from types import SimpleNamespace
        from uuid import uuid4
        from zipfile import ZipFile

        from fastapi import FastAPI, HTTPException
        from backend.local_tables import routes, worker

        class SyntheticUpload:
            async def stream(self):
                yield b"Date,Quantity,UnitPrice,CustomerID,OrderID,Country,Item\n"
                for n in range(36):
                    yield f"{2020+n//12}-{1+n%12:02d}-01,2,19,B,I{n},Bay,A\n".encode()

        with TemporaryDirectory() as d, patch.object(routes,"process",worker.run):
            profile = SimpleNamespace(root=Path(d),signing=token_hex(32))
            user = SimpleNamespace(user_id=uuid4(),session_id=uuid4())
            grant = SimpleNamespace(authorization_version=1)
            ds = SimpleNamespace(get_project=lambda *_:grant)
            app = FastAPI()
            with patch("backend.product_facade.studio_profile.profile_port",return_value=8846):
                routes.mount(app,ds,"test",lambda *_:user,lambda *_:user,profile)
            self.addCleanup(app.router.on_shutdown[-1])
            api = {r.name:r.endpoint for r in app.routes}
            project, uid = uuid4(),uuid4()
            asyncio.run(api["stage"](project,uid,"csv",SyntheticUpload()))
            for _ in range(100):
                if api["get"](project,uid)["stage"]=="ready":
                    break
                sleep(.02)
            self.assertEqual(api["get"](project,uid)["stage"],"ready")
            # Inject only the old planner response. The real route signs and
            # persists it, then handles every read with today's policy.
            old = step(data(),HORIZON+". "+ORDER)
            old["context"].pop("forecast_policy",None)
            old["context"]["sections"].insert(1,None)
            old["sections"].insert(1,dict(text="rule",report=None,missing=["unbound"],extra=None))
            with patch.object(routes,"investigate_brief",return_value=old):
                key = api["ask"](project,uid,routes.Question(text="old"))["turn"]
            ledger = profile.root/"tables"/uid.hex/"turns"
            original = ledger.read_bytes()
            request = routes.Snapshot(keys=[key])
            with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as trace:
                reply = api["history"](project,uid,key)["reply"]
                self.assertEqual(reply["sections"][0]["missing"],["review"])
                self.assertEqual(reply["sections"][2]["report"]["panels"][0]["value"],"38.00")
                with self.assertRaises(HTTPException) as rejected:
                    api["ask"](project,uid,routes.Question(text="#1 compare backtests",previous=key))
                self.assertEqual(rejected.exception.status_code,409)
                deck = api["presentation"](project,uid,request)
                with ZipFile(BytesIO(b64decode(deck["payload"]))) as files:
                    content = b" ".join(files.read(n) for n in files.namelist() if n.startswith("ppt/slides/slide"))
                self.assertNotIn(b"OUTLOOK",content)
                self.assertIn(b"38.00",content)
                grant.authorization_version += 1
                for name,arg in (("history",key),("presentation",request)):
                    with self.assertRaises(HTTPException) as denied:
                        api[name](project,uid,arg)
                    self.assertEqual(denied.exception.status_code,404)
                self.assertEqual(trace.call_count,0)
                self.assertEqual(ledger.read_bytes(),original)

    def test_legacy_partial_and_detail(self):
        result = data()
        safe = step(result,HORIZON+". "+ORDER)
        old = deepcopy(safe)
        old["context"].pop("forecast_policy",None)
        self.assertEqual(requirements.history_view(old),old)
        old["context"]["sections"].insert(1,None)
        old["sections"].insert(1,dict(text="unknown rule", report=None, extra=None, missing=["unbound"]))
        detail = deepcopy(safe["sections"][0]["report"])
        detail["context"]["brief"] = old["context"]
        original = deepcopy(old)
        with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as trace:
            for r in (old,detail):
                self.assertTrue(requirements.needs_review(r["context"]))
                self.assertNotIn(b"STUDIO     /     OUTLOOK",xml(requirements.history_view(r)))
            turns = {k:dict(report=r,previous=parent,text=k) for k,r,parent in (
                ("root",old,None),("detail",detail,"root"),("fresh",safe,None))}
            restored = snapshots(turns)
            self.assertIn(b"38.00",xml(restored[0]["report"]))
            self.assertFalse(any(b"STUDIO     /     OUTLOOK" in xml(e["report"]) for e in restored[:2]))
            self.assertEqual(restored[2]["report"],safe)
            self.assertEqual(old,original)
            self.assertEqual(trace.call_count,0)
