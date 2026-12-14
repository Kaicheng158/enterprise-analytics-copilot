"""Local, explicit planner-call review. No provider, replay or execution authority."""
from typing import Callable, Literal
from uuid import UUID

from pydantic import Field

from backend.product_facade.models import ProductContract
from .checkpoint_store import canonical_json_sha256
from .dynamic_models import DynamicLeaseV1
from .dynamic_planner_calls import DynamicPlannerCallStore, PlannerCallLedgerError, HEX


class ReviewTicket(ProductContract):
    version: Literal["planner-review-v1"] = "planner-review-v1"
    execution_id: UUID
    call_id: UUID
    request_sha256: str = Field(pattern=HEX)
    state: Literal["reserved", "ambiguous"]
    reserved_cost_microusd: int = Field(ge=0)
    checkpoint_version: int = Field(ge=0)
    fencing_token: int = Field(gt=0)
    reviewer: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,127}$")


class ReviewDecision(ProductContract):
    ticket_sha256: str = Field(pattern=HEX)
    outcome: Literal["defer", "confirmed_failed", "confirmed_completed_unusable"]
    evidence_sha256: str = Field(pattern=HEX)


class PlannerReview:
    """Bind actor and permission check from trusted server context, never a Draft."""

    def __init__(self, store: DynamicPlannerCallStore, *, actor: str,
                 can_review: Callable[[str, UUID], bool]):
        self.store = store
        self.actor = actor
        self.can_review = can_review

    def inspect(self, call_id: UUID, *, lease: DynamicLeaseV1,
                checkpoint_version: int) -> ReviewTicket:
        execution = lease.execution_id
        if (self.can_review(self.actor, execution) is not True
                or not self.store.authorized(execution)):
            raise PlannerCallLedgerError("review_denied")
        record = self.store.get_call(call_id)
        if record.execution_id != execution or record.state not in {"reserved", "ambiguous"}:
            raise PlannerCallLedgerError("review_unavailable")
        return ReviewTicket(
            execution_id=execution, call_id=call_id, reviewer=self.actor,
            request_sha256=record.request_sha256, state=record.state,
            reserved_cost_microusd=record.reserved_cost_microusd,
            checkpoint_version=checkpoint_version, fencing_token=lease.fencing_token,
        )

    def submit(self, call_id: UUID, decision: ReviewDecision, *,
               lease: DynamicLeaseV1, checkpoint_version: int) -> str:
        ticket = self.inspect(call_id, lease=lease, checkpoint_version=checkpoint_version)
        digest = canonical_json_sha256(ticket.model_dump(mode="json"))
        if digest != decision.ticket_sha256:
            raise PlannerCallLedgerError("review_stale")
        if decision.outcome == "defer":
            return "review_pending"
        # The existing transaction owns CAS, lease expiry, scope and conflict checks.
        record = self.store.reconcile_call(
            call_id, decision=decision.outcome, actor_id=self.actor,
            evidence_sha256=decision.evidence_sha256, lease=lease,
            expected_checkpoint_version=checkpoint_version,
        )
        return record.state
