"""Rolling replay must be tied to a live original, grant, session and journal version."""
import asyncio
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import Cookie, FastAPI, Header, HTTPException

from backend.local_tables import operating_import, operating_routes as route


class Replay(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory(prefix="eac-studio-tables-"))).resolve()
        self.profile = SimpleNamespace(root=root, origin="http://127.0.0.1:18856", signing=uuid4().hex)
        self.project, self.uid, self.grant = uuid4(), uuid4(), "scope"
        self.slot = Lock()
        self.path = root / "synthetic.csv"
        self.path.write_text("InvoiceDate,StockCode,Quantity,UnitPrice,RecordID\n" + "".join(
            f"2026-01-{i:02d},A,1,3,private-{i}\n" for i in range(5,26)))
        self.meta = dict(digest=sha256(self.path.read_bytes()).hexdigest(), until=time()+600)
        self.row = route.store.EMPTY
        self.before_write = self.after_read = lambda: None

        def authorize(project, token, csrf, write, *, weekly=False):
            if project != self.project or not write or csrf != "test":
                raise HTTPException(403)
            return self.grant if weekly else "owner"

        def snapshot(uid, owner):
            if uid != self.uid or owner != "owner":
                raise HTTPException(404)
            return self.path, self.meta.copy()

        def read(module, path, options, bound, timeout):
            self.assertTrue(self.slot.locked())
            self.assertEqual(module, "backend.local_tables.operating_import")
            self.assertEqual(bound, route.ROLLING_OUTPUT if "rolling" in options else route.MAX_OUTPUT)
            result = operating_import.read(path, **options)
            self.after_read()
            return json.dumps(result).encode()

        def transact(profile, user, pid, expected, change, *, binding, csrf):
            self.assertEqual((pid, binding, csrf), (self.project, self.grant, "test"))
            if change:
                self.before_write()
                if expected != self.row[0]:
                    raise HTTPException(409, "weekly_changed")
                updated = change(self.row[2])
                if updated != self.row[2]:  # Match weekly_store._save's no-op CAS semantics.
                    self.row = (uuid4().hex, self.row[1] or int(time())+3600, updated)
            return self.row

        self.reader = self.enterContext(patch.object(route, "isolated_result", side_effect=read))
        self.enterContext(patch.object(route.store, "transact", side_effect=transact))
        self.app = FastAPI()
        self.app.state.enterprise_demo = self.app.state.weekly_examples = True
        route.mount_import_check(self.app, "/{project_id}", self.profile, authorize,
                                 Cookie(alias="session", default=None), Header(alias="X-CSRF-Token", default=None),
                                 snapshot, self.slot, lambda token, csrf: "test")
        self.choices = dict(through="2026-01-18", currency="AUD", basis="net", age=60, cycle=30, period="recent",
                            confirmed=True, chosen=dict(products=dict(sheet=0,mapping=dict(day=0,sku=1,qty=2,price=3,id=4))))
        self.body = dict(ticket=self.call("inspect", {})["ticket"], choices=self.choices, consent=True, version="")

    def call(self, op, body, status=200, token="session1"):
        async def post():
            path = f"/{self.project}/{self.uid}/operating/{op}"
            events = []

            async def receive():
                return dict(type="http.request", body=json.dumps(body).encode(), more_body=False)

            async def send(event):
                events.append(event)

            headers = [(b"content-type",b"application/json"), (b"cookie",("session="+token).encode()),
                       (b"x-csrf-token",b"test")]
            await self.app(dict(type="http",asgi={"version":"3.0"},http_version="1.1",method="POST",scheme="http",
                                path=path,raw_path=path.encode(),query_string=b"",headers=headers,
                                server=("test",80),client=("test",1)),receive,send)
            data = json.loads(b"".join(e.get("body",b"") for e in events))
            self.assertEqual(events[0]["status"],status,data)
            if status == 200:
                self.assertIn(b"no-store",dict(events[0]["headers"])[b"cache-control"])
            return data
        return asyncio.run(post())

    def test_raw_scope_and_consent(self):
        for change in ({"consent":1},{"report":{}},{"key":"bad"},{"version":False}):
            self.call("save",dict(self.body,**change),422)
        self.call("save",self.body,409,token="session2")
        self.call("save",dict(self.body,choices=dict(self.choices,period="single")),422)
        self.app.state.weekly_examples = False
        self.call("save",self.body,404)
        self.assertEqual(self.reader.call_count,1)
        self.assertEqual(self.row,route.store.EMPTY)

    def test_expiry_revocation_and_busy(self):
        with self.slot:
            self.call("save",self.body,409)
        self.after_read = lambda: setattr(self,"grant","renamed")
        self.call("save",self.body,409)
        self.grant, self.after_read = "scope", lambda: None
        clock = self.enterContext(patch.object(route, "time"))
        clock.time.return_value = time()
        self.before_write = lambda: setattr(clock.time, "return_value", self.meta["until"])
        self.call("save",self.body,410)
        self.assertEqual(self.row,route.store.EMPTY)
        self.assertFalse(self.slot.locked())

    def test_only_products_and_private_index_never_returned(self):
        self.choices["chosen"]["stock"] = {"sheet":1}
        saved = self.call("save",self.body)
        self.assertTrue(self.row[2]["ids"])
        self.assertNotIn(self.row[2]["ids"],str(saved))
        self.assertNotIn("private-",str(self.row))
        self.assertNotIn("stock",str(self.row))
        self.call("save",self.body,409)
        review = dict(self.body, version=saved["version"], choices=dict(self.choices,period="single",through="2026-01-25"))
        result = self.call("next",review)
        self.assertEqual(result["reports"][0]["week"]["net"],2100)
        self.assertNotIn(self.row[2]["ids"],str(result))
        self.call("next",review,409)

    def test_later_bad_quantity_identified_without_storing_or_disclosing_row(self):
        self.path.write_text(self.path.read_text().replace("01-22,A,1,", "01-22,A,invalid,"))
        self.meta.update(digest=sha256(self.path.read_bytes()).hexdigest())
        self.body.update(ticket=self.call("inspect", {})["ticket"])
        saved = self.call("save", self.body)
        review = dict(self.body, version=saved["version"],
                      choices=dict(self.choices, period="single", through="2026-01-25"))
        error = self.call("next", review, 422)
        self.assertEqual(error["detail"], dict(code="operating_issue", reason="units", cell="C19"))
        self.assertEqual(self.row[0], saved["version"])
        self.assertFalse(self.row[2]["reports"])

    def test_adjacent_full_scope_review_deduplicates_and_keeps_only_summaries(self):
        # Reversal product without a prior observation or a place on the watchlist.
        self.path.write_text(self.path.read_text()+"2026-01-21,B,-1,6,private-r\n")
        self.meta.update(digest=sha256(self.path.read_bytes()).hexdigest())
        self.body.update(ticket=self.call("inspect", {})["ticket"])
        saved = self.call("save", self.body)
        self.assertEqual(saved["baseline"]["investigation"]["net"], [2100, 2100])
        self.assertNotIn("projection", saved)
        review = dict(self.body, version=saved["version"],
                      choices=dict(self.choices, period="single", through="2026-01-25"))
        self.call("next", dict(review, adjacent=True), 422)
        other = dict(review["choices"], chosen=dict(products=dict(sheet=1, mapping={})))
        self.call("next", dict(review, choices=other), 422)
        result = self.call("next", review)
        report, = result["reports"]
        self.assertEqual(result["baseline"], saved["baseline"])
        self.assertEqual(report["week"]["rows"], 8)
        self.assertFalse(report["comparable"])
        self.assertIsNone(report["items"][0]["delta"])
        evidence = report["investigation"]
        self.assertEqual(evidence["net"], [2100, 1500])
        self.assertEqual(evidence["growth"], "-28.57")
        self.assertEqual(evidence["focus"]["sku"], "B")
        self.assertEqual(evidence["adjusted"]["growth"], "0.00")
        self.assertNotIn("private-", str(self.row))
        self.assertEqual(result, self.call("next", dict(review, version=result["version"])))
        self.assertEqual(result["records"], [])

    def test_changed_file_cannot_supply_the_previous_week(self):
        saved = self.call("save", self.body)
        self.path.write_text(self.path.read_text().replace("01-13,A,1,", "01-13,A,30,"))
        self.meta.update(digest=sha256(self.path.read_bytes()).hexdigest())
        review = dict(self.body, ticket=self.call("inspect", {})["ticket"], version=saved["version"],
                      choices=dict(self.choices, period="single", through="2026-01-25"))
        result = self.call("next", review)
        self.assertNotIn("investigation", result["reports"][0])
        self.assertEqual(result["baseline"], saved["baseline"])

    def test_cas_while_recomputing(self):
        self.before_write = lambda: setattr(self,"row",("peer",0,None))
        self.call("save",self.body,409)
        self.assertEqual(self.row,("peer",0,None))
