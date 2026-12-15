from decimal import Decimal
import json
from pathlib import Path
import runpy
from time import monotonic
import unittest
from unittest.mock import patch
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from backend.synthesis.insight import RegionalInsight, MockJournal
from backend.planning.extended_frontier import RevenueGoal
from backend.planning.dynamic_state import DynamicStateError
from tests.db import test_grounded as old
from tests.db.test_dynamic_mock_integration import Response

ROOT=Path("eval/datasets/insight-v1")
GATE=json.loads((ROOT/"gate.json").read_text())
check=runpy.run_path(str(ROOT/"oracle.py"))["check"]


class Insights(unittest.TestCase):
    fixture=old.GroundedTests
    smoke=fixture.smoke
    setUp=fixture.setUp
    setup_dataset=fixture.setup_dataset
    prepare=fixture.prepare
    rebuild=fixture.rebuild
    opener=fixture.opener
    context=fixture.context

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass.__func__(cls)
        with old.base.psycopg.connect(**old.base.fixture.fixtures.DatasetAnalysisDatabaseTests.database) as conn:
            conn.execute((ROOT/"local.sql").read_text())

    def build(self,name):
        rows=GATE["fixtures"][name]
        source=("region,revenue\n"+"".join(f"{n},{v}.00\n" for n,v in rows)).encode()
        upload=self.h.upload
        def replace(*args,**kwargs):
            return upload(*args,**dict(kwargs,source=source))
        with patch.object(self.h,"upload",replace):
            self.prepare()
        self.ids=[]
        for direction in ("highest","lowest"):
            if self.ids:
                self.goal=RevenueGoal(direction=direction)
                self.metrics.reverse()
                self.rebuild()
                self.eid=self.controller.submit(question=self.goal.question,scope_key="fixture",
                                                idempotency_key="two").execution_id
            res=self.worker.run(self.eid,question=self.goal.question,worker_id="verified")
            self.assertEqual(res.outcome,"completed",res)
            self.ids.append(self.eid)
        self.allowed=True
        self.sent=0
        self.trace={str(e):{r.step_id:r.model_dump(mode="json") for r in self.store.list_receipts(e)}
                    for e in self.ids}
        return rows

    def service(self):
        def auth(e):
            return self.context(e).model_copy(update={"authorized":self.allowed})
        return RegionalInsight(self.store,auth,self.controller.planner.catalog,*self.ids)

    def respond(self,request,timeout):
        self.sent+=1
        self.assertEqual(request.host,"mock.invalid")
        body=json.loads(request.data)
        obj=json.loads(body["messages"][1]["content"])
        self.assertNotIn("sha256",str(obj))
        facts=obj["facts"]
        reverse=Decimal(facts[2]["value"])<Decimal(facts[5]["value"])
        return Response(dict(token=obj["token"],format={"brief":"short","compare":"chart",
            "diagnose":"report"}[obj["task"]],gap=str(Decimal(facts[1]["value"])-Decimal(facts[4]["value"])),
            relation="lower" if reverse else "higher",citations=[x["id"] for x in facts],
            lead="contrast" if reverse else "gap"))

    def test_matrix(self):
        for name in GATE["fixtures"]:
            if name!="standard":
                self.setUp()
                self.goal=RevenueGoal()
            rows=self.build(name)
            for task in GATE["tasks"]:
                for arm in GATE["arms"]:
                    start=monotonic()
                    opener=self.respond if arm=="mock" else None
                    out=self.service().answer(task,mock_opener=opener)
                    elapsed=monotonic()-start
                    check(rows,task,out,self.trace)
                    if opener:
                        self.assertEqual(out,self.service().answer(task,mock_opener=self.respond))
                    print("VERIFIED",name,task,arm,round(elapsed,4),out["text"],flush=True)
                for fault in ("amount","scope","cause","source","omit"):
                    bad=deepcopy(out)
                    if fault=="amount":
                        bad["evidence"][1]["value"]="123456"
                    if fault=="scope":
                        bad["executions"].reverse()
                    if fault=="cause":
                        bad["text"]+=" because ads"
                    if fault=="source":
                        bad["sources"][0]["normalized_sha256"]="0"*64
                    if fault=="omit":
                        bad["evidence"].pop()
                    with self.assertRaises(AssertionError):
                        check(rows,task,bad,self.trace)
            self.assertEqual(self.sent,3)
        with self.assertRaisesRegex(RuntimeError,"mock_budget_exhausted"):
            MockJournal(self.h.connections).reserve("extra","extra")
        with self.h.connections() as conn:
            self.assertEqual(conn.execute("SELECT count(*),sum(reserved) FROM insight_mock_calls "
                "WHERE state='ready'").fetchone(),(9,27000))


class Faults(unittest.TestCase):
    fixture=old.GroundedTests
    smoke=fixture.smoke
    setUpClass=classmethod(Insights.setUpClass.__func__)
    setUp=fixture.setUp
    setup_dataset=fixture.setup_dataset
    prepare=fixture.prepare
    rebuild=fixture.rebuild
    opener=fixture.opener
    context=fixture.context
    build=Insights.build
    service=Insights.service
    respond=Insights.respond

    def test_recovery(self):
        self.build("standard")
        def timeout(*args,**kwargs):
            self.sent+=1
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            self.service().answer("brief",mock_opener=timeout)
        with self.assertRaisesRegex(RuntimeError,"manual_review_required"):
            self.service().answer("brief",mock_opener=self.respond)
        self.assertEqual(self.sent,1)
        def reject(request,timeout):
            reply=self.respond(request,timeout)
            reply.data=reply.data.replace(b"higher",b"lower")
            return reply
        with self.assertRaisesRegex(ValueError,"invalid_insight"):
            self.service().answer("compare",mock_opener=reject)
        with self.assertRaises(RuntimeError):
            self.service().answer("compare",mock_opener=self.respond)
        started,release=Event(),Event()
        def wait(request,timeout):
            started.set()
            self.assertTrue(release.wait(30))
            self.allowed=False
            return self.respond(request,timeout)
        with ThreadPoolExecutor(2) as pool:
            first=pool.submit(self.service().answer,"diagnose",mock_opener=wait)
            self.assertTrue(started.wait(30))
            try:
                with self.assertRaisesRegex(RuntimeError,"manual_review_required"):
                    self.service().answer("diagnose",mock_opener=self.respond)
            finally:
                release.set()
            with self.assertRaises(DynamicStateError):
                first.result()
        with self.assertRaises(DynamicStateError):
            self.service().answer("diagnose",mock_opener=self.respond)
        self.allowed=True
        self.assertIsNotNone(self.service().answer("diagnose",mock_opener=self.respond)["report"])
        with self.h.connections() as conn, conn.transaction():
            self.assertEqual(conn.execute("SELECT state,reserved FROM insight_mock_calls ORDER BY state").fetchall(),
                [("ready",3000),("rejected",3000),("unknown",3000)])
            conn.execute("UPDATE insight_mock_calls SET checksum='bad' WHERE state='ready'")
        with self.assertRaises(ValueError):
            self.service().answer("diagnose",mock_opener=self.respond)
        self.assertEqual(self.sent,3)
