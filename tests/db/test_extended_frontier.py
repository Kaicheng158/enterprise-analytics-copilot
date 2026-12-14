"""Synthetic requests, real authorized CSV tools and durable PostgreSQL records."""
from datetime import datetime, timezone, timedelta
import json
from copy import deepcopy
import runpy
from time import monotonic
from pathlib import Path
import unittest
from urllib.error import URLError

import psycopg

from backend.planning.extended_frontier import RevenueGoal, build_extended_worker
from backend.planning.extended_frontier_store import ExtendedState, ExtendedLedger, ExtendedPolicy
from backend.planning.dynamic_state import DynamicStateError
from backend.planning.dynamic_controller import InjectedCrash
from tests.db import test_dynamic_real_tool_smoke as fixture
from tests.db.test_dynamic_mock_integration import Response

ROOT = Path(__file__).resolve().parents[2] / "eval/datasets/extended-v2"


review = runpy.run_path(str(ROOT / "reviewer.py"))["review"]


class ExtendedTests(unittest.TestCase):
    smoke = fixture.DynamicRealToolSmokeTests
    setup_dataset = smoke.setup_dataset
    context = smoke.context

    @classmethod
    def setUpClass(cls):
        cls.smoke.setUpClass.__func__(cls)
        with psycopg.connect(**fixture.fixtures.DatasetAnalysisDatabaseTests.database) as conn:
            conn.execute((ROOT / "local.sql").read_text())

    def setUp(self):
        self.smoke.setUp(self)
        self.now = datetime.now(timezone.utc) - timedelta(seconds=45)
        self.store = ExtendedState(self.h.connections, idempotency_secret=b"synthetic-extended-local-secret-32-bytes",
                                   clock=lambda: self.now, lease_ttl_seconds=30)
        self.goal = RevenueGoal()
        self.metrics = ["sum", "average"]
        self.fault = None

    def opener(self, request, timeout):
        public = json.loads(json.loads(request.data)["messages"][1]["content"])
        self.requests.append(public)
        done = public["completed_steps"]
        n = len(done)
        if self.fault == "timeout" and n == 3:
            raise URLError("synthetic unknown")
        draft = dict(version="dynamic-executable-frontier-v2", phase=public["phase"],
                     action="complete", steps=[], clarification_codes=[], reason_code="task_complete")
        if not done:
            draft.update(action="plan", steps=[dict(
                step_id="rank_region", tool_name="rank_dataset_revision",
                arguments=dict(table_index=1, dimension="region", measure="revenue",
                               aggregation="sum", direction=self.goal.direction, limit=1))])
        elif n <= len(self.metrics):
            metric = self.metrics[n-1]
            token = public["references"][0]["token"]
            if self.fault == "forged" and n == 2:
                token = "f"*64
            draft.update(action="continue", steps=[dict(
                step_id=f"measure_{n}", tool_name="aggregate_dataset_revision",
                depends_on=[done[-1]], reference_token=token,
                arguments=dict(table_index=1, limit=1, group_by=[],
                               filters=[dict(field="region", operator="eq",
                                             values=["__typed_result_reference__"])],
                               aggregations=[dict(result_id=metric, function=metric, field="revenue")]))])
        self.drafts.append(draft)
        return Response(draft)

    def prepare(self, variant=False, **limits):
        self.setup_dataset(variant)
        self.ledger = ExtendedLedger(self.h.connections, authorization_check=lambda e: self.context(e).authorized,
                                     settings=ExtendedPolicy(enabled=True, **limits), clock=lambda: self.now)
        self.rebuild()
        self.eid = self.controller.submit(question=self.goal.question, scope_key="fixture",
                                          idempotency_key="one").execution_id

    def rebuild(self, after_complete=None):
        self.controller, self.worker = build_extended_worker(
            goal=self.goal, store=self.store, ledger=self.ledger, analysis=self.analysis,
            binding=self.binding, executor=self.executor, authorization_context=self.context,
            mock_opener=self.opener, after_complete=after_complete,
        )

    def execute(self):
        return self.controller.run(self.eid, question=self.goal.question, worker_id="controller")

    def trace(self):
        snap = self.store.snapshot(self.eid)
        with self.h.connections() as conn:
            plans = self.store._revisions(conn, self.eid)
        return dict(snapshot=snap.model_dump(mode="json"),
                    receipts=[r.model_dump(mode="json") for r in self.store.list_receipts(self.eid)],
                    plans=[p.model_dump(mode="json") for p in plans],
                    calls=[self.ledger.for_revision(self.eid, i).model_dump(mode="json")
                           for i in range(snap.budget.planner_interactions)])

    def gate(self, case="north"):
        started = monotonic()
        result = self.worker.run(self.eid, question=self.goal.question, worker_id="verified")
        elapsed = round(monotonic()-started, 3)
        self.assertEqual(result.outcome, "completed", result)
        trace = self.trace()
        self.assertEqual(len(self.requests), len(trace["calls"]))
        self.assertEqual(review(case, trace), "PASS")
        type(self).evidence.append(dict(case=self._testMethodName, seconds=elapsed, trace=trace))
        return trace

    def test_north(self):
        self.prepare()
        trace = self.gate()
        for fault in ("unit", "token", "direction", "cost", "status", "input", "incomplete"):
            wrong = deepcopy(trace)
            if fault == "unit":
                wrong["receipts"][1]["output"]["rows"][0]["measures"][0]["result"]["unit"] = "EUR"
            elif fault == "token":
                wrong["plans"][2]["steps"][0]["result_bindings"][0]["reference"]["producer_step_id"] = "measure_1"
            elif fault == "direction":
                wrong["plans"][0]["steps"][0]["arguments"]["direction"] = "lowest"
            elif fault == "cost":
                wrong["snapshot"]["budget"]["estimated_cost_microusd"] = 0
            elif fault == "input":
                wrong["receipts"][2]["input_sha256"] = "f"*64
            elif fault == "incomplete":
                wrong["receipts"].pop()
            else:
                wrong["snapshot"]["status"] = "blocked"
            self.assertEqual(review("north", wrong), "FAIL", fault)

    def test_south(self):
        self.prepare(True)
        self.gate("south")

    def test_reverse_metric_order(self):
        self.metrics.reverse()
        self.prepare()
        self.gate()

    def test_lowest(self):
        self.goal = RevenueGoal(direction="lowest")
        self.prepare()
        self.gate("lowest")

    def test_short(self):
        self.goal = RevenueGoal(include_average=False)
        self.metrics = ["sum"]
        self.prepare()
        self.gate("short")

    def blocked(self, reason, calls):
        with self.assertRaisesRegex(DynamicStateError, reason):
            self.execute()
        snap = self.store.snapshot(self.eid)
        self.assertEqual(snap.status, "blocked")
        self.assertIsNone(snap.final_output)
        self.assertEqual(len(self.requests), calls)
        self.assertEqual(snap.budget.estimated_cost_microusd, calls*5000)

    def test_early(self):
        self.metrics = ["sum"]
        self.prepare()
        self.blocked("premature_complete", 3)

    def test_forged(self):
        self.fault = "forged"
        self.prepare()
        self.blocked("draft_reference_invalid", 3)

    def test_repeat(self):
        self.metrics = ["sum", "sum"]
        self.prepare()
        self.blocked("metric_scope", 3)

    def test_wrong(self):
        self.metrics = ["max"]
        self.prepare()
        self.blocked("metric_scope", 2)

    def test_continue_at_limit(self):
        self.metrics.append("min")
        self.prepare()
        self.blocked("stop_required", 4)

    def test_budget(self):
        self.prepare(max_reserved_cost_microusd=19999)
        self.blocked("cost_budget", 3)

    def test_unknown_fourth(self):
        self.fault = "timeout"
        self.prepare()
        for _ in range(2):
            with self.assertRaisesRegex(DynamicStateError, "reconciliation_required"):
                self.execute()
            self.rebuild()
        self.assertEqual(len(self.requests), 4)
        self.assertEqual(self.ledger.for_revision(self.eid, 3).state, "ambiguous")
        self.assertEqual(self.store.snapshot(self.eid).budget.estimated_cost_microusd, 20000)

    def crash_receipt(self):
        with self.assertRaises(InjectedCrash):
            self.controller.run(self.eid, question=self.goal.question,
                                worker_id="original", crash_after_receipts=2)
        self.now += timedelta(seconds=31)
        self.rebuild()

    def test_recover_receipt(self):
        self.prepare()
        self.crash_receipt()
        self.gate()

    def test_recover_final_draft(self):
        def crash(number):
            if number == 3:
                raise InjectedCrash("final draft")
        self.prepare()
        self.rebuild(crash)
        with self.assertRaises(InjectedCrash):
            self.execute()
        self.now += timedelta(seconds=31)
        self.rebuild()
        self.gate()

    def test_revocation(self):
        self.prepare()
        project = self.context(self.eid).project_id
        self.crash_receipt()
        self.h.authorization.revoke_project(self.h.owner, project)
        result = self.worker.run(self.eid, question=self.goal.question, worker_id="after-revoke")
        self.assertNotEqual(result.outcome, "completed")
        self.assertEqual(len(self.requests), 2)
        self.assertIsNone(self.store.snapshot(self.eid).final_output)

    def test_changed_goal_on_restart(self):
        self.prepare()
        self.crash_receipt()
        self.goal = RevenueGoal(direction="lowest")
        self.rebuild()
        self.blocked("extended_goal_changed", 2)

    def test_checkpoint_integrity_on_restart(self):
        self.prepare()
        self.crash_receipt()
        with self.h.connections() as conn, conn.transaction():
            conn.execute("UPDATE agent_runtime.checkpoints SET state_sha256=%s "
                         "WHERE execution_id=%s AND sequence=(SELECT max(sequence) "
                         "FROM agent_runtime.checkpoints WHERE execution_id=%s)",
                         ("0"*64, self.eid, self.eid))
        with self.assertRaisesRegex(DynamicStateError, "checkpoint_integrity"):
            self.execute()
        self.assertEqual(len(self.requests), 2)

    def test_deadline(self):
        self.prepare()
        self.crash_receipt()
        self.now += timedelta(seconds=30)
        with self.assertRaisesRegex(DynamicStateError, "time_limit"):
            self.execute()
        self.assertEqual(len(self.requests), 2)
        self.assertIsNone(self.store.snapshot(self.eid).final_output)

    def test_token_budget(self):
        self.prepare(max_reserved_output_tokens=3199)
        self.blocked("output_budget", 3)
