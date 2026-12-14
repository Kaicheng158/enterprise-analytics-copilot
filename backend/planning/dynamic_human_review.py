"""Local, explicit planner-call review. No provider, replay or execution authority."""
from contextlib import contextmanager, nullcontext
from typing import Callable, Literal
from uuid import UUID

from pydantic import Field

from backend.product_facade.models import ProductContract
from .checkpoint_store import canonical_json_sha256
from .dynamic_postgres_store import PostgresDynamicStateStore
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
                 can_review: Callable[[str, UUID], bool], runtime: PostgresDynamicStateStore):
        self.runtime = runtime
        self.store = store
        self.actor = actor
        self.can_review = can_review

    def inspect(self, call_id: UUID, *, lease: DynamicLeaseV1,
                checkpoint_version: int) -> ReviewTicket:
        execution = lease.execution_id
        if (self.can_review(self.actor, execution) is not True
                or not self.store.authorized(execution)):
            raise PlannerCallLedgerError("review_denied")
        with self._transaction(call_id, lease, checkpoint_version) as ledger:
            record = ledger.get_call(call_id)
            return self._ticket(record, lease, checkpoint_version)

    def _ticket(self, record, lease, checkpoint_version):
        execution = lease.execution_id
        call_id = record.call_id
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
        if (self.can_review(self.actor, lease.execution_id) is not True
                or not self.store.authorized(lease.execution_id)):
            raise PlannerCallLedgerError("review_denied")
        with self._transaction(call_id, lease, checkpoint_version, decision) as ledger:
            ticket = self._ticket(ledger.get_call(call_id), lease, checkpoint_version)
            if canonical_json_sha256(ticket.model_dump(mode="json")) != decision.ticket_sha256:
                raise PlannerCallLedgerError("review_stale")
            if decision.outcome == "defer":
                return "review_pending"
            record = ledger.reconcile_call(
                call_id, decision=decision.outcome, actor_id=self.actor,
                evidence_sha256=decision.evidence_sha256, lease=lease,
                expected_checkpoint_version=checkpoint_version,
            )
            return record.state

    @contextmanager
    def _transaction(self, call_id, lease, version, decision=None):
        """Use one connection. Inner ledger transactions become savepoints."""
        if self.store.schema != "agent_runtime" or self.runtime.schema != self.store.schema:
            raise PlannerCallLedgerError("review_schema_invalid")
        execution = lease.execution_id
        with self.store.connections() as conn, conn.transaction():
            conn.execute("SET LOCAL lock_timeout = '5s'")
            grant = conn.execute(
                "SELECT active FROM agent_runtime.review_grants "
                "WHERE execution_id=%s AND actor=%s FOR SHARE",
                (execution, self.actor),
            ).fetchone()
            if grant != (True,):
                raise PlannerCallLedgerError("review_denied")
            # Preserve the execution-shell adapter for revision zero. Never
            # replace the shared ledger connection factory across threads.
            ledger = type(self.store)(
                lambda: nullcontext(conn), authorization_check=self.store.authorized,
                settings=self.store.settings, clock=self.store.clock,
            )
            _, payload, snapshot = ledger._guard(conn, lease, version)
            checksum = conn.execute(
                "SELECT state_sha256 FROM agent_runtime.checkpoints "
                "WHERE execution_id=%s AND sequence=%s", (execution, version),
            ).fetchone()
            if checksum != (canonical_json_sha256(payload),):
                raise PlannerCallLedgerError("review_checkpoint_integrity")
            if snapshot.execution_id != execution or payload.get("in_flight"):
                raise PlannerCallLedgerError("review_unsafe_checkpoint")
            call = ledger._locked_call(conn, call_id)
            if call.execution_id != execution or call.state not in {"reserved", "ambiguous"}:
                raise PlannerCallLedgerError("review_unavailable")
            if decision and decision.outcome != "defer":
                if call.state == "reserved":
                    raise PlannerCallLedgerError("review_in_flight")
                other = conn.execute(
                    "SELECT 1 FROM agent_runtime.dynamic_planner_calls WHERE execution_id=%s "
                    "AND call_id<>%s AND state IN ('reserved','ambiguous')",
                    (execution, call_id),
                ).fetchone()
                if other:
                    raise PlannerCallLedgerError("review_other_unresolved")
            if decision:
                proof = conn.execute(
                    "SELECT 1 FROM agent_runtime.review_evidence WHERE call_id=%s "
                    "AND request_sha256=%s AND outcome=%s AND evidence_sha256=%s FOR SHARE",
                    (call_id, call.request_sha256, decision.outcome, decision.evidence_sha256),
                ).fetchone()
                if not proof:
                    raise PlannerCallLedgerError("review_evidence_missing")
            if (self.can_review(self.actor, execution) is not True
                    or not ledger.authorized(execution)):
                raise PlannerCallLedgerError("review_denied")
            ledger._guard(conn, lease, version)
            yield ledger
            if decision is None:
                return
            conn.execute(
                "INSERT INTO agent_runtime.review_audit "
                "(ticket_sha256,call_id,evidence_sha256,actor,outcome,checkpoint_version,fencing_token) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                (decision.ticket_sha256, call_id, decision.evidence_sha256, self.actor,
                 decision.outcome, version, lease.fencing_token),
            )
            audit = conn.execute(
                "SELECT call_id,actor,outcome,checkpoint_version,fencing_token "
                "FROM agent_runtime.review_audit WHERE ticket_sha256=%s AND evidence_sha256=%s "
                "FOR SHARE", (decision.ticket_sha256, decision.evidence_sha256),
            ).fetchone()
            if audit != (call_id, self.actor, decision.outcome, version, lease.fencing_token):
                raise PlannerCallLedgerError("review_audit_conflict")
            if (self.can_review(self.actor, execution) is not True
                    or not ledger.authorized(execution)):
                raise PlannerCallLedgerError("review_denied")
            if decision.outcome == "defer":
                ledger._guard(conn, lease, version)
                return
            # Human waiting time can exceed the planning deadline. Stop without
            # granting more compute or removing any recorded budget charges.
            row, payload, current = self.runtime._guard(
                conn, lease, version + 1, snapshot.active_revision_sha256,
            )
            if current.budget != snapshot.budget:
                raise PlannerCallLedgerError("review_budget_changed")
            blocked = current.model_copy(update={
                "status": "blocked", "stop_reason": "planner_call_reconciled",
                "final_output": None,
            })
            self.runtime._write_checkpoint(conn, row, blocked, payload, terminal=True)
