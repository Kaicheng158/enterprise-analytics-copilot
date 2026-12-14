"""Synthetic review gate. Real records and contracts, mocked database boundary."""
from contextlib import nullcontext
from datetime import datetime, timezone
import unittest
from unittest.mock import Mock
from uuid import uuid4

from pydantic import ValidationError

from backend.planning.checkpoint_store import canonical_json_sha256
from backend.planning.dynamic_human_review import PlannerReview, ReviewDecision
from backend.planning.dynamic_models import DynamicLeaseV1
from backend.planning.dynamic_planner_calls import (
    DynamicPlannerCallStore, PlannerCallLedgerError, PlannerCallRecord,
)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        now = datetime.now(timezone.utc)
        self.record = PlannerCallRecord(
            call_id=uuid4(), execution_id=uuid4(), state="ambiguous",
            revision_number=1, interaction_number=2, request_sha256="a"*64,
            prompt_sha256="b"*64, model_config_sha256="c"*64,
            reserved_cost_microusd=5000, reserved_input_tokens=100,
            reserved_output_tokens=50, created_at=now, updated_at=now,
        )
        self.store = Mock(spec=DynamicPlannerCallStore)
        self.store.authorized = Mock(return_value=True)
        self.store.get_call.return_value = self.record
        self.allowed = Mock(return_value=True)
        self.service = PlannerReview(self.store, actor="operator", can_review=self.allowed, runtime=Mock())
        self.service._transaction = Mock(side_effect=lambda *args: nullcontext(self.store))
        self.call = self.record.call_id
        self.lease = DynamicLeaseV1(execution_id=self.record.execution_id,
                                    worker_id="worker", fencing_token=3)
        self.ctx = dict(lease=self.lease, checkpoint_version=7)
        self.ticket = self.service.inspect(self.call, **self.ctx)
        self.data = dict(ticket_sha256=canonical_json_sha256(self.ticket.model_dump(mode="json")),
                         outcome="confirmed_failed", evidence_sha256="d"*64)

    def submit(self):
        return self.service.submit(self.call, ReviewDecision(**self.data), **self.ctx)

    def blocked(self):
        with self.assertRaises(PlannerCallLedgerError):
            self.submit()
        self.store.reconcile_call.assert_not_called()

    def test_closed_outcomes(self):
        for outcome, state in [("confirmed_failed", "reconciled_failed"),
                               ("confirmed_completed_unusable", "reconciled_unusable")]:
            self.data["outcome"] = outcome
            self.store.reconcile_call.return_value.state = state
            self.assertEqual(self.submit(), state)
            self.store.reconcile_call.assert_called_once_with(
                self.call, decision=outcome, evidence_sha256="d"*64,
                actor_id="operator", lease=self.lease, expected_checkpoint_version=7)
            self.store.reconcile_call.reset_mock()

    def test_defer_preserves_hold(self):
        self.data["outcome"] = "defer"
        self.assertEqual(self.submit(), "review_pending")
        self.store.reconcile_call.assert_not_called()
        self.assertNotIn("draft", self.ticket.model_dump())

    def test_revoked(self):
        self.allowed.return_value = False
        self.blocked()
        self.allowed.return_value = True
        self.store.authorized.return_value = False
        self.blocked()
        self.assertEqual(self.store.get_call.call_count, 1)

    def test_stale_version_or_fence(self):
        self.ctx["checkpoint_version"] = 8
        self.blocked()
        self.ctx.update(checkpoint_version=7, lease=self.lease.model_copy(update={"fencing_token": 4}))
        self.blocked()

    def test_scope_state_and_replay(self):
        for change in (dict(execution_id=uuid4()), dict(state="reserved"),
                       dict(state="reconciled_failed"), dict(request_sha256="e"*64)):
            self.store.get_call.return_value = self.record.model_copy(update=change)
            self.blocked()

    def test_reviewer_change(self):
        self.service.actor = "other"
        self.blocked()

    def test_no_retry_or_actor_override(self):
        for change in (dict(outcome="retry"), dict(actor="admin"), dict(evidence_sha256="")):
            with self.assertRaises(ValidationError):
                ReviewDecision(**{**self.data, **change})

    def test_transaction_conflict_propagates_once(self):
        self.store.reconcile_call.side_effect = PlannerCallLedgerError("conflict")
        with self.assertRaisesRegex(PlannerCallLedgerError, "conflict"):
            self.submit()
        self.store.reconcile_call.assert_called_once()
