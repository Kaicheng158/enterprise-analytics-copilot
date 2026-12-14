"""Disposable PostgreSQL only. No provider, customer or production connection."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier
import unittest
from unittest.mock import patch

import psycopg

from backend.planning.checkpoint_store import canonical_json_sha256
from backend.planning.dynamic_human_review import PlannerReview, ReviewDecision
from backend.planning.dynamic_planner_calls import PlannerCallLedgerError
from backend.planning.dynamic_state import DynamicStateError
from tests.db import test_dynamic_planner_calls as fixtures


class HumanReviewDatabaseTests(unittest.TestCase):
    fixture = fixtures.DynamicPlannerCallDatabaseTests
    cleanup_database = classmethod(fixture.cleanup_database.__func__)
    connections = fixture.connections
    new_ledger = fixture.new_ledger
    reserve = fixture.reserve
    version = fixture.version

    @classmethod
    def setUpClass(cls):
        cls.fixture.setUpClass.__func__(cls)
        ddl = Path(__file__).resolve().parents[2] / "eval/datasets/human-review-v1/local.sql"
        with psycopg.connect(**cls.database) as conn:
            conn.execute(ddl.read_text())

    def setUp(self):
        self.fixture.setUp(self)
        self.call = self.reserve().call_id
        self.review = PlannerReview(self.ledger, actor="reviewer", runtime=self.runtime,
                                    can_review=lambda actor, execution: True)
        with psycopg.connect(**self.database) as conn:
            conn.execute("INSERT INTO agent_runtime.review_grants VALUES (%s,'reviewer',true)",
                         (self.execution_id,))
        if self._testMethodName != "test_reserved":
            self.ledger.mark_call_ambiguous(
                self.call, safe_error_code="provider_outcome_unknown", lease=self.lease,
                expected_checkpoint_version=self.version(),
            )
        self.ctx = dict(lease=self.lease, checkpoint_version=self.version())
        self.before = self.runtime.snapshot(self.execution_id)

    def prepare(self, outcome="confirmed_failed", proof="d", service=None):
        ticket = (service or self.review).inspect(self.call, **self.ctx)
        with psycopg.connect(**self.database) as conn:
            conn.execute("INSERT INTO agent_runtime.review_evidence VALUES (%s,%s,%s,%s)",
                         (self.call, ticket.request_sha256, outcome, proof*64))
        return ReviewDecision(ticket_sha256=canonical_json_sha256(ticket.model_dump(mode="json")),
                              outcome=outcome, evidence_sha256=proof*64)

    def audit_count(self):
        with psycopg.connect(**self.database) as conn:
            return conn.execute("SELECT count(*) FROM agent_runtime.review_audit").fetchone()[0]

    def submit(self, decision):
        return self.review.submit(self.call, decision, **self.ctx)

    def test_reserved(self):
        with self.assertRaisesRegex(PlannerCallLedgerError, "review_in_flight"):
            self.submit(self.prepare())
        self.assertEqual(self.ledger.get_call(self.call).state, "reserved")

    def test_revocation_between_precheck_and_lock(self):
        decision = self.prepare()

        def revoke(actor, execution):
            with psycopg.connect(**self.database) as conn:
                conn.execute("UPDATE agent_runtime.review_grants SET active=false")
            return True

        self.review.can_review = revoke
        with self.assertRaisesRegex(PlannerCallLedgerError, "review_denied"):
            self.submit(decision)
        self.assertEqual(self.audit_count(), 0)
        self.assertEqual(self.version(), self.before.checkpoint_version)

    def test_proof_binding(self):
        decision = self.prepare()
        for change in (dict(outcome="confirmed_completed_unusable"), dict(evidence_sha256="f"*64)):
            with self.assertRaisesRegex(PlannerCallLedgerError, "review_evidence_missing"):
                self.submit(decision.model_copy(update=change))
        self.assertEqual(self.audit_count(), 0)

    def test_defer_and_duplicate(self):
        pending = self.prepare("defer")
        for _ in range(2):
            self.assertEqual(self.submit(pending), "review_pending")
        self.assertEqual(self.audit_count(), 1)
        self.assertEqual(self.runtime.snapshot(self.execution_id), self.before)
        decision = self.prepare(proof="e")
        self.assertEqual(self.submit(decision), "reconciled_failed")
        with self.assertRaisesRegex(PlannerCallLedgerError, "stale_fence"):
            self.submit(decision)
        self.assertEqual(self.audit_count(), 2)
        self.assertEqual(self.version(), self.before.checkpoint_version + 2)

    def test_worker_takeover_after_deadline(self):
        old = self.prepare()
        self.db_now += timedelta(minutes=5)
        replacement = self.runtime.acquire_lease(self.execution_id, worker_id="worker-b")
        with self.assertRaisesRegex(PlannerCallLedgerError, "stale_fence"):
            self.submit(old)
        self.ctx["lease"] = replacement
        with self.assertRaisesRegex(PlannerCallLedgerError, "checkpoint_conflict"):
            self.submit(old)
        self.ctx["checkpoint_version"] = self.version()
        with self.assertRaisesRegex(PlannerCallLedgerError, "review_stale"):
            self.submit(old)
        fresh = self.prepare("confirmed_completed_unusable", "e")
        self.assertEqual(self.submit(fresh), "reconciled_unusable")
        snapshot = self.runtime.snapshot(self.execution_id)
        self.assertEqual(snapshot.status, "blocked")
        self.assertEqual(snapshot.budget, self.before.budget)
        self.assertIsNone(snapshot.final_output)
        self.assertIsNone(snapshot.lease_owner)
        with self.assertRaisesRegex(DynamicStateError, "terminal"):
            self.runtime.acquire_lease(self.execution_id, worker_id="worker-c")
        with self.assertRaisesRegex(PlannerCallLedgerError, "unusable"):
            self.ledger.usable_draft(self.call)

    def test_competing_reviewers(self):
        with psycopg.connect(**self.database) as conn:
            conn.execute("INSERT INTO agent_runtime.review_grants VALUES (%s,'second',true)",
                         (self.execution_id,))
        other = PlannerReview(self.ledger, actor="second", runtime=self.runtime,
                              can_review=self.review.can_review)
        candidates = [(self.review, self.prepare()),
                      (other, self.prepare("confirmed_completed_unusable", "e", other))]
        barrier = Barrier(2)

        def run(pair):
            service, decision = pair
            barrier.wait(timeout=10)
            try:
                return service.submit(self.call, decision, **self.ctx)
            except PlannerCallLedgerError as exc:
                return exc.code

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(run, candidates))
        self.assertCountEqual(results, ["planner_call_stale_fence", self.ledger.get_call(self.call).state])
        self.assertEqual(self.audit_count(), 1)
        with psycopg.connect(**self.database) as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM agent_runtime.review_audit a JOIN "
                "agent_runtime.dynamic_planner_call_reconciliations r USING(call_id) "
                "WHERE a.actor=r.actor_id AND a.outcome=r.decision AND a.evidence_sha256=r.evidence_sha256"
            ).fetchone(), (1,))

    def test_atomic_rollback(self):
        decision = self.prepare()
        with patch.object(self.runtime, "_write_checkpoint", side_effect=RuntimeError("crash")):
            with self.assertRaisesRegex(RuntimeError, "crash"):
                self.submit(decision)
        self.assertEqual(self.audit_count(), 0)
        self.assertEqual(self.ledger.get_call(self.call).state, "ambiguous")
        self.assertEqual(self.runtime.snapshot(self.execution_id), self.before)
        self.assertEqual(self.submit(decision), "reconciled_failed")

    def test_corrupt_checkpoint(self):
        decision = self.prepare()
        with psycopg.connect(**self.database) as conn:
            conn.execute("UPDATE agent_runtime.checkpoints SET state_sha256=%s WHERE sequence=%s",
                         ("0"*64, self.version()))
        with self.assertRaisesRegex(PlannerCallLedgerError, "review_checkpoint_integrity"):
            self.submit(decision)
        self.assertEqual(self.audit_count(), 0)

    def test_audit_conflict_rolls_back(self):
        decision = self.prepare()
        with psycopg.connect(**self.database) as conn:
            conn.execute(
                "INSERT INTO agent_runtime.review_audit "
                "(ticket_sha256,call_id,evidence_sha256,actor,outcome,checkpoint_version,fencing_token) "
                "VALUES (%s,%s,%s,'different','defer',1,1)",
                (decision.ticket_sha256, self.call, decision.evidence_sha256),
            )
        with self.assertRaisesRegex(PlannerCallLedgerError, "review_audit_conflict"):
            self.submit(decision)
        self.assertEqual(self.ledger.get_call(self.call).state, "ambiguous")
        self.assertEqual(self.runtime.snapshot(self.execution_id), self.before)

    def test_late_revocation_rolls_back(self):
        decision = self.prepare()
        checks = iter((True, True, False))
        self.review.can_review = lambda actor, execution: next(checks)
        with self.assertRaisesRegex(PlannerCallLedgerError, "review_denied"):
            self.submit(decision)
        self.assertEqual(self.audit_count(), 0)
        self.assertEqual(self.ledger.get_call(self.call).state, "ambiguous")
        self.assertEqual(self.runtime.snapshot(self.execution_id), self.before)

    def test_two_outstanding_calls_stay_on_hold(self):
        self.reserve(interaction=2, request="f"*64)
        self.ctx["checkpoint_version"] = self.version()
        with self.assertRaisesRegex(PlannerCallLedgerError, "review_other_unresolved"):
            self.submit(self.prepare())
        self.assertEqual(self.audit_count(), 0)
        self.assertEqual(self.ledger.get_call(self.call).state, "ambiguous")

    def mock_agent(self):
        from tests.db.test_dynamic_mock_integration import DynamicMockIntegrationTests
        agent = DynamicMockIntegrationTests("runTest")
        agent.database = self.database
        agent.setUp()
        agent.now = lambda: self.db_now
        return agent

    def test_unknown_initial_request_through_worker_restart(self):
        from urllib.error import URLError

        def timeout(draft):
            raise URLError("synthetic timeout")

        agent = self.mock_agent()
        agent.mutate = timeout
        controller = agent.controller()
        execution = agent.submit(controller).execution_id
        with self.assertRaisesRegex(DynamicStateError, "reconciliation"):
            agent.run_execution(controller, execution)
        call = agent.ledger.for_revision(execution, 0)
        self.assertEqual(call.state, "ambiguous")
        with psycopg.connect(**self.database) as conn:
            conn.execute("INSERT INTO agent_runtime.review_grants VALUES (%s,'operator',true)",
                         (execution,))
            conn.execute("INSERT INTO agent_runtime.review_evidence VALUES (%s,%s,%s,%s)",
                         (call.call_id, call.request_sha256, "confirmed_failed", "d"*64))
        lease = agent.store.acquire_lease(execution, worker_id="review-worker")
        before = agent.store.snapshot(execution)
        ctx = dict(lease=lease, checkpoint_version=before.checkpoint_version)
        review = PlannerReview(agent.ledger, runtime=agent.store, actor="operator",
                               can_review=lambda actor, key: key == execution)
        ticket = review.inspect(call.call_id, **ctx)
        decision = ReviewDecision(
            ticket_sha256=canonical_json_sha256(ticket.model_dump(mode="json")),
            outcome="confirmed_failed", evidence_sha256="d"*64,
        )
        self.assertEqual(review.submit(call.call_id, decision, **ctx), "reconciled_failed")
        with self.assertRaisesRegex(DynamicStateError, "terminal"):
            agent.run_execution(agent.controller(), execution)
        after = agent.store.snapshot(execution)
        self.assertEqual(after.status, "blocked")
        self.assertEqual(after.budget, before.budget)
        self.assertEqual(agent.ledger.for_revision(execution, 0).reserved_cost_microusd,
                         call.reserved_cost_microusd)
        self.assertEqual(len(agent.requests), 1)
        self.assertEqual(agent.h.calls, [])
        self.assertEqual(self.audit_count(), 1)

    def test_user_clarification_is_not_reconciliation(self):
        agent = self.mock_agent()
        agent.test_initial_clarification()
        self.assertEqual(self.audit_count(), 0)
        self.assertEqual(len(agent.requests), 1)
