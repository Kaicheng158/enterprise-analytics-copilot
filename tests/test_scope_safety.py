"""S1 supplementary safety: do not confuse a scope instruction with a method."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import outlook, requirements
from backend.local_tables.reader import Stop
from backend.local_tables.slides import snapshots
from tests.test_scope_contract import source, lines, oracle, GROUPS, HORIZON, ORDER, step, xml


class ScopeSafety(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = lines(GROUPS[0],0)
        cls.s = source(cls.rows)
        cls.pair = HORIZON+". "+ORDER

    def test_unsupported_never_becomes_local(self):
        for qualifier in ("Make sure no Dune orders are used anywhere",
                          "All calculations should be restricted to River",
                          "Use Dune for all calculations",
                          "For all calculations apply a private filter",
                          "所有计算仅允许南岭","每个指标只用未提供的清单",
                          "Remove Cedar from all calculations except order averages"):
            with self.subTest(qualifier=qualifier), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                with self.assertRaises(Stop):
                    step(self.s,self.pair+". "+qualifier)
                self.assertEqual(spy.call_count,0)

    def test_scope_changes_mask_superseded_pages(self):
        full=step(self.s,self.pair)
        first=step(self.s,"Exclude Cedar from all calculations",full)
        other=step(self.s,"Instead exclude River from all calculations",first)
        turns={k:dict(previous=p,report=r,text=k) for k,p,r in
               [("a",None,full),("b","a",first),("c","b",other),("s",None,full)]}
        a,b,c,s=snapshots(turns)
        for old in (a,b):
            self.assertNotIn(b"STUDIO     /     ORDERS",xml(old["report"]))
        self.assertIn(oracle([row for row in self.rows if row["group"]!="River"])[2].encode(),xml(c["report"]))
        self.assertEqual(s["report"],full)

    def test_old_mixed_result_cannot_be_reused(self):
        full=deepcopy(step(self.s,self.pair))
        ctx=full["context"]
        ctx.pop("scope_policy",None)
        ctx["questions"][0]+=" · For every calculation exclude Dune"
        detail=deepcopy(full["sections"][1]["report"])
        detail["context"]["brief"]=ctx
        for r in (full,detail):
            self.assertTrue(requirements.needs_review(r["context"]))
            view=requirements.history_view(r)
            self.assertFalse(any(s["report"] for s in view["sections"]))
            self.assertNotIn(b"STUDIO     /     ORDERS",xml(view))
        legacy=deepcopy(step(self.s,self.pair))
        legacy["context"].pop("scope_policy")
        legacy["context"]["nodes"][0]["forecast_spec"]["constraints"] = ["No Cedar orders"]
        self.assertTrue(requirements.needs_review(legacy["context"]))
        self.assertNotIn(b"STUDIO     /     ORDERS",xml(requirements.history_view(legacy)))
        old_data=dict(self.s)
        old_data.pop("order_groups",None)
        r=step(old_data,self.pair+". Exclude Dune from all calculations")
        self.assertIsNone(r["sections"][1]["report"])
        self.assertTrue(r["sections"][0]["report"])

    def test_attached_and_missing_horizon(self):
        for q in (HORIZON+" excluding Dune. "+ORDER,
                  "预测2023年至2024年的GMV，排除Dune。计算平均订单金额"):
            forecast,ticket=step(self.s,q)["sections"]
            self.assertEqual(forecast["report"]["rows"],sum(x["group"]!="Dune" for x in self.rows))
            self.assertEqual(ticket["report"]["rows"],len(self.rows))
        for short in ("Forecast GMV","预测GMV"):
            r=step(self.s,short+". Exclude Cedar from all calculations. "+ORDER)
            self.assertEqual(r["rows"],sum(x["group"]!="Cedar" for x in self.rows))
            self.assertEqual(r["source_rows"],len(self.rows))
            self.assertEqual(r["sections"][1]["report"]["rows"],r["rows"])

    def test_data_values_in_unassigned_clauses(self):
        base=step(self.s,self.pair)
        for constraint in ("No Cedar orders in any calculation","Do not analyze Dune",
                           "River must be left out","Leave Dune out of the entire request",
                           "River 的数据都不要算","全程不算 Cedar","Every number must be for Dune",
                           "No rows from Cedar please","No River orders"):
            with self.subTest(constraint=constraint), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                with self.assertRaises(Stop):
                    step(self.s,self.pair+". "+constraint)
                with self.assertRaises(Stop):
                    step(self.s,constraint,base)
                self.assertEqual(spy.call_count,0)

    def test_signed_scope_upgrade(self):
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
                    yield f"{2020+n//12}-{1+n%12:02d}-01,2,19,B,I{n},Mesa,A\n".encode()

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
            old=step(self.s,self.pair)
            old["context"].pop("scope_policy")
            old["context"]["nodes"][0]["forecast_spec"]["constraints"]=["Exclude Mesa from all calculations"]
            old["context"]["questions"][0]+=" · Exclude Mesa from all calculations"
            with patch.object(routes,"investigate_brief",return_value=old):
                key=api["ask"](project,uid,routes.Question(text="legacy"))["turn"]
            ledger=profile.root/"tables"/uid.hex/"turns"
            original=ledger.read_bytes()
            with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as fit:
                reply=api["history"](project,uid,key)["reply"]
                self.assertEqual([s["missing"] for s in reply["sections"]],[["scope"],["scope"]])
                with self.assertRaises(HTTPException) as blocked:
                    api["ask"](project,uid,routes.Question(text="#2 more details",previous=key))
                self.assertEqual(blocked.exception.status_code,409)
                request=routes.Snapshot(keys=[key])
                deck=api["presentation"](project,uid,request)
                with ZipFile(BytesIO(b64decode(deck["payload"]))) as files:
                    content=b" ".join(files.read(n) for n in files.namelist() if n.startswith("ppt/slides/slide"))
                self.assertEqual(content.count(b"EVIDENCE GAP"),2)
                self.assertNotIn(b"ORDERS",content)
                grant.authorization_version+=1
                for name,arg in (("history",key),("presentation",request)):
                    with self.assertRaises(HTTPException) as denied:
                        api[name](project,uid,arg)
                    self.assertEqual(denied.exception.status_code,404)
                self.assertEqual(fit.call_count,0)
                self.assertEqual(ledger.read_bytes(),original)

    def test_compound_clause(self):
        for q in ("For all calculations, exclude Dune, "+HORIZON+" and "+ORDER,
                  "所有计算排除Dune，同时预测2023年至2024年的GMV并计算平均订单金额",
                  "将Dune从所有计算中排除。"+self.pair):
            with self.subTest(q=q):
                r=step(self.s,q)
                self.assertEqual(len(r["sections"]),2)
                self.assertEqual(r["sections"][1]["report"]["panels"][0]["value"],
                                 oracle([x for x in self.rows if x["group"]!="Dune"])[2])
