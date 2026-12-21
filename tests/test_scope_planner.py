"""SP1 adversarial provider tests on the real signed table endpoints."""
import asyncio
import json
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from time import sleep
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException

from backend.local_tables import outlook, routes, worker, paragraph
from backend.planning.table_scope import OFFLINE
from tests.test_forecast_contract import HORIZON, ORDER, step, xml
from tests.test_scope_contract import lines, source


class Upload:
    async def stream(self):
        yield b"Date,Quantity,UnitPrice (USD),CustomerID,OrderID,Country,Item\n"
        for r in lines(("Park","Marsh","Valley"), 12):
            yield (",".join(r[k] for k in ("date","units","price","client","order","group","item"))+"\n").encode()


class Provider:
    change = None

    def propose(self, request):
        self.request = request
        raw = OFFLINE.propose(request)
        if self.change:
            return self.change(raw)
        return raw


def faults():
    for key,value in (("sql","select 1"),("policy","future"),("revision","f"*64),("request","0"*64),
                      ("selectors",[]),("goals",[]),("tool","execute")):
        yield key,lambda raw,k=key,v=value: json.dumps(dict(json.loads(raw),**{k:v}))
    for kind,key,value in (("selectors","operation","exclude"),("selectors","argument","marsh"),
                           ("selectors","target","orders"),("selectors","replace",True),
                           ("selectors","replace",0),("goals","metric","average_order_value"),
                           ("goals","depends_on",[]),("goals","depends_on",[1]),
                           ("goals","depends_on",[0,0]),("goals","depends_on",[False])):
        def change(raw,k=kind,field=key,v=value):
            obj = json.loads(raw)
            obj[k][0][field] = v
            return json.dumps(obj)
        yield (kind,key,value),change
    yield "duplicate",lambda raw:'{"policy":"table-scope-v1",'+raw[1:]
    yield "extra",lambda raw:json.dumps(dict(json.loads(raw),goals=json.loads(raw)["goals"]*2))
    yield "large",lambda raw:raw+" "*8192
    yield "exception",lambda raw:1/0


class PlannerBoundary(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        profile = SimpleNamespace(root=Path(temp.name),signing=token_hex(32))
        user = SimpleNamespace(user_id=uuid4(),session_id=uuid4())
        self.grant = SimpleNamespace(authorization_version=1)
        ds = SimpleNamespace(get_project=lambda *_:self.grant)
        app = FastAPI()
        self.mock = Provider()
        with patch("backend.product_facade.studio_profile.profile_port",return_value=8846):
            routes.mount(app,ds,"test",lambda *_:user,lambda *_:user,profile,planner=self.mock)
        self.addCleanup(app.router.on_shutdown[-1])
        self.api = {r.name:r.endpoint for r in app.routes}
        self.ids = (uuid4(),uuid4())
        self.folder = profile.root/"tables"/self.ids[1].hex
        with patch.object(routes,"process",worker.run):
            asyncio.run(self.api["stage"](*self.ids,"csv",Upload()))
            for _ in range(100):
                if self.api["get"](*self.ids)["stage"]=="ready":
                    break
                sleep(.02)
            self.assertEqual(self.api["get"](*self.ids)["stage"],"ready")
        self.query = ". ".join([HORIZON,ORDER,"For both metrics, use Park and no other market"])

    def ask(self, **options):
        return self.api["ask"](*self.ids,routes.Question(text=self.query,**options))

    def blocked(self, fault, code):
        self.mock.change = fault
        with patch.object(paragraph,"execute",wraps=paragraph.execute) as run, \
             patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
            with self.assertRaises(HTTPException) as exc:
                self.ask()
            self.assertEqual(exc.exception.status_code,code)
            run.assert_not_called()
            spy.assert_not_called()
        self.assertFalse((self.folder/"turns").exists())

    def test_bad_candidates(self):
        tests = list(faults())
        self.assertEqual(len(tests),21)
        for key,fault in tests:
            with self.subTest(key=key):
                self.blocked(fault,422)
        self.assertEqual(self.api["history"](*self.ids)["turns"],[])
        self.mock.change = None
        answer = self.ask()
        self.assertEqual(answer["planning"]["policy"],"table-scope-v1")
        self.assertNotIn("Marsh",self.mock.request.model_dump_json())
        self.assertEqual(self.api["history"](*self.ids,answer["turn"])["reply"],answer)
        self.assertEqual(self.ask()["turn"],answer["turn"])
        self.assertEqual(len(self.api["history"](*self.ids)["turns"]),1)

    def test_access_changed(self):
        def revoke(raw):
            self.grant.authorization_version += 1
            return raw
        self.blocked(revoke,404)

    def test_revision_changed(self):
        def invalidate(raw):
            with (self.folder/"report").open("ab") as out:
                out.write(b" ")
            return raw
        self.blocked(invalidate,409)

    def test_replay_after_branch_change(self):
        first = self.ask()
        self.query = "Instead for both metrics, use Marsh alone"
        next_turn = self.ask(previous=first["turn"])
        raw = OFFLINE.propose(self.mock.request)
        self.mock.change = lambda _:raw
        ledger = (self.folder/"turns").read_bytes()
        with patch.object(paragraph,"execute") as run, self.assertRaises(HTTPException) as exc:
            self.ask(previous=next_turn["turn"])
        self.assertEqual(exc.exception.status_code,422)
        run.assert_not_called()
        self.assertEqual((self.folder/"turns").read_bytes(),ledger)


class ScopeInteractions(TestCase):
    def test_method_not_erased(self):
        data = source(lines(("Park","Vale","Oak"), 8))
        with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
            r = step(data,". ".join([HORIZON,"Use a proprietary model for this forecast",
                                     ORDER,"For both tasks, consider Park alone"]))
            self.assertIsNone(r["sections"][0]["report"])
            self.assertEqual(r["sections"][1]["report"]["scope"]["group"],"Park")
            self.assertNotIn(b"OUTLOOK",xml(r))
            spy.assert_not_called()

    def test_mixed_scope_and_ambiguous_label(self):
        data = source(lines(("Park","Park region","Vale"),5))
        with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
            r = step(data,". ".join([HORIZON,ORDER,"Limit average order value to Vale",
                                     "For the forecast, consider Park region alone"]))
            self.assertIsNone(r["sections"][0]["report"])
            self.assertEqual(r["sections"][1]["report"]["scope"]["group"],"Vale")
            spy.assert_not_called()
