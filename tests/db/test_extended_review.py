"""PV2-05b must also close unknown final calls in the extended budget shape."""
import unittest
import psycopg

from backend.planning.checkpoint_store import canonical_json_sha256
from backend.planning.dynamic_human_review import PlannerReview, ReviewDecision
from backend.planning.dynamic_state import DynamicStateError
from tests.db import test_extended_frontier as chain


class ExtendedReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        chain.ExtendedTests.setUpClass()
        cls.addClassCleanup(chain.ExtendedTests.doClassCleanups)
        database = chain.fixture.fixtures.DatasetAnalysisDatabaseTests.database
        with psycopg.connect(**database) as conn:
            conn.execute((chain.ROOT.parent / "human-review-v1/local.sql").read_text())

    def test_fourth_unknown_to_audited_stop(self):
        agent = chain.ExtendedTests("test_unknown_fourth")
        self.addCleanup(agent.doCleanups)
        agent.setUp()
        agent.test_unknown_fourth()
        call = agent.ledger.for_revision(agent.eid, 3)
        with agent.h.connections() as conn, conn.transaction():
            conn.execute("INSERT INTO agent_runtime.review_grants VALUES (%s,'operator',true)",
                         (agent.eid,))
            conn.execute("INSERT INTO agent_runtime.review_evidence VALUES (%s,%s,%s,%s)",
                         (call.call_id, call.request_sha256, "confirmed_completed_unusable", "e"*64))
        lease = agent.store.acquire_lease(agent.eid, worker_id="review-worker")
        before = agent.store.snapshot(agent.eid)
        service = PlannerReview(agent.ledger, runtime=agent.store, actor="operator",
                                can_review=lambda actor, eid: eid == agent.eid)
        ctx = dict(lease=lease, checkpoint_version=before.checkpoint_version)
        ticket = service.inspect(call.call_id, **ctx)
        decision = ReviewDecision(ticket_sha256=canonical_json_sha256(ticket.model_dump(mode="json")),
                                  evidence_sha256="e"*64, outcome="confirmed_completed_unusable")
        self.assertEqual(service.submit(call.call_id, decision, **ctx), "reconciled_unusable")
        after = agent.store.snapshot(agent.eid)
        self.assertEqual(after.status, "blocked")
        self.assertIsNone(after.final_output)
        self.assertEqual(after.budget, before.budget)
        self.assertEqual(len(agent.store.list_receipts(agent.eid)), 3)
        with self.assertRaisesRegex(DynamicStateError, "terminal"):
            agent.execute()
        self.assertEqual(len(agent.requests), 4)
        with agent.h.connections() as conn:
            self.assertEqual(conn.execute(
                "SELECT count(*) FROM agent_runtime.review_audit WHERE call_id=%s AND fencing_token=%s",
                (call.call_id, lease.fencing_token)).fetchone(), (1,))
