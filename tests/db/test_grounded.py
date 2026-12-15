import json
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.planning.dynamic_state import DynamicStateError
from backend.planning.extended_frontier import RevenueGoal
from backend.synthesis.grounded import LocalGroundedSession
from tests.db import test_extended_frontier as base

gate = json.loads(Path("eval/datasets/grounded-v1/gate.json").read_text())


class GroundedTests(unittest.TestCase):
    smoke = base.ExtendedTests.smoke
    setUpClass = classmethod(base.ExtendedTests.setUpClass.__func__)
    setUp = base.ExtendedTests.setUp
    setup_dataset = smoke.setup_dataset
    context = smoke.context
    prepare = base.ExtendedTests.prepare
    rebuild = base.ExtendedTests.rebuild
    opener = base.ExtendedTests.opener

    def run_case(self, case):
        self.prepare(case == "south")
        result = self.worker.run(self.eid, question=self.goal.question, worker_id="verified")
        self.assertEqual(result.outcome,"completed")
        self.allowed = True
        self.calls = 0
        self.bad = None
        direction, region, total, *avg = gate["expected"][case]
        for mode in ("report","chart","short"):
            session = self.session(mode)
            answer = session.publish()
            self.assertEqual(session.read(),answer)
            self.assertIn(region,answer.text)
            self.assertIn(total+" USD",answer.text)
            self.assertTrue(answer.limitation)
            self.assertEqual(len(answer.evidence),2+len(avg))
            if avg:
                self.assertIn(avg[0]+" USD",answer.text)
            if mode == "report":
                self.assertIn("最高" if direction=="highest" else "最低",answer.report.title)
                self.assertEqual(answer.report.sources[0].dataset_revision_id,self.binding.dataset_revision_id)
            if mode == "chart":
                self.assertIn(direction,answer.chart.title)
                self.assertEqual({s.label:s.values[0] for s in answer.chart.series},
                                 {"Total revenue (USD)":total, **({"Mean revenue per row (USD)":avg[0]} if avg else {})})
        self.allowed = False
        with self.assertRaises(DynamicStateError):
            session.read()

    def session(self, mode="report"):
        def context(eid):
            return self.context(eid).model_copy(update={"authorized":self.allowed})
        return LocalGroundedSession(self.store,self.eid,self.goal,context,self.respond,mode,self.controller.planner.catalog)

    def respond(self, request, timeout):
        self.calls += 1
        obj = json.loads(json.loads(request.data)["messages"][1]["content"])
        obj["order"].reverse()
        if self.bad == "timeout":
            raise TimeoutError
        if self.bad == "revoke":
            self.allowed = False
        if self.bad == "omit":
            obj["order"].pop()
        if self.bad == "replay":
            obj["token"] = "0"*64
        if self.bad == "invent":
            obj["cause"] = "East earned 999 EUR because of ads"
        response = base.Response(obj)
        if self.bad == "role":
            response.data = response.data.replace(b'assistant',b'user')
        if self.bad == "malformed":
            response.data = b'{'
        return response

    def test_north(self):
        self.run_case("north")
        self.allowed = True
        for fault in ("omit","replay","invent","role","malformed","timeout","revoke"):
            self.bad = fault
            session = self.session()
            before = self.calls
            with self.assertRaises((ValueError,TimeoutError,DynamicStateError),msg=fault):
                session.publish()
            with self.assertRaises((ValueError,DynamicStateError)):
                session.publish()
            self.assertEqual(self.calls,before+1)
            with self.assertRaises(ValueError):
                session.read()
        self.allowed = True
        receipts = list(self.store.list_receipts(self.eid))
        receipts[1] = receipts[1].model_copy(update={"input_sha256":"0"*64})
        with patch.object(self.store,"list_receipts",return_value=receipts), self.assertRaises(ValueError):
            self.session().publish()

    def test_south(self):
        self.run_case("south")

    def test_reverse(self):
        self.metrics.reverse()
        self.run_case("north")

    def test_lowest(self):
        self.goal = RevenueGoal(direction="lowest")
        self.run_case("lowest")

    def test_short(self):
        self.goal = RevenueGoal(include_average=False)
        self.metrics = ["sum"]
        self.run_case("short")

    def test_integrity(self):
        from psycopg import sql
        self.prepare()
        result = self.worker.run(self.eid, question=self.goal.question, worker_id="verified")
        self.assertEqual(result.outcome, "completed")
        self.allowed, self.calls, self.bad = True, 0, None
        session = self.session()
        answer = session.publish()
        receipts = self.store.list_receipts(self.eid)
        for link in answer.evidence:
            raw, = [r for r in receipts if r.step_id == link.receipt.step_id]
            self.assertEqual(raw.output_sha256, link.receipt.output_sha256)
            self.assertEqual([answer.sources[i].normalized_sha256 for i in link.source_indexes],
                             [s["normalized_sha256"] for s in raw.output["sources"]])
        with self.h.connections() as conn, conn.transaction():
            changed = conn.execute(sql.SQL("UPDATE {} SET state_sha256=%s WHERE execution_id=%s")
                         .format(self.store._table("checkpoints")), ("0"*64,self.eid))
            self.assertGreater(changed.rowcount, 0)
        with self.assertRaisesRegex(DynamicStateError,"extended_checkpoint_integrity"):
            session.read()
        with self.assertRaisesRegex(DynamicStateError,"extended_checkpoint_integrity"):
            self.session().publish()
        self.assertEqual(self.calls,1)
