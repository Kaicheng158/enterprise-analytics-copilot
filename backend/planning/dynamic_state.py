"""Thread-safe offline state adapter for bounded dynamic-planning tests.

This is not a production store and does not replace PostgresCheckpointStore.
It models the same CAS/fencing/idempotency guarantees before a later migration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from threading import RLock
from typing import Any
from uuid import UUID

from .checkpoint_models import PersistentStepReceipt
from .checkpoint_store import canonical_json_sha256
from .dynamic_models import (
    DynamicCumulativeBudgetV1,
    DynamicExecutionSnapshotV1,
    DynamicLeaseV1,
    DynamicPlanRevisionV1,
    DynamicPlanningLimitsV1,
)


def dynamic_plan_revision_sha256(revision: DynamicPlanRevisionV1) -> str:
    return canonical_json_sha256(revision.model_dump(mode="json"))


def dynamic_steps_signature(steps) -> str:
    return canonical_json_sha256(
        [
            {
                "tool_name": step.tool_name,
                "arguments": step.arguments,
                "result_bindings": [
                    item.model_dump(mode="json") for item in step.result_bindings
                ],
            }
            for step in steps
        ]
    )


class DynamicStateError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass
class _DynamicRecord:
    scope_key: str
    idempotency_digest: str
    request_sha256: str
    revisions: tuple[DynamicPlanRevisionV1, ...]
    active_revision_sha256: str
    checkpoint_version: int
    lease_owner: str | None
    fencing_token: int
    status: str
    budget: DynamicCumulativeBudgetV1
    completed_step_ids: tuple[str, ...] = ()
    receipts: dict[str, PersistentStepReceipt] = field(default_factory=dict)
    in_flight: set[str] = field(default_factory=set)
    final_output: dict[str, Any] | None = None
    stop_reason: str | None = None
    started_ms: int = 0
    progress_signatures: tuple[str, ...] = ()


class InMemoryDynamicStateStore:
    """Offline CAS/fencing model; all mutations are serialized by one lock."""

    def __init__(self, limits: DynamicPlanningLimitsV1 | None = None):
        self.limits = limits or DynamicPlanningLimitsV1()
        self._records: dict[UUID, _DynamicRecord] = {}
        self._idempotency: dict[tuple[str, str], UUID] = {}
        self._lock = RLock()

    @staticmethod
    def _idempotency_digest(scope_key: str, key: str) -> str:
        if not scope_key or len(scope_key) > 160 or not key or len(key) > 160:
            raise ValueError("invalid dynamic idempotency scope")
        return sha256(f"{scope_key}\0{key}".encode()).hexdigest()

    def find_idempotent(
        self, *, scope_key: str, idempotency_key: str, request_sha256: str
    ) -> DynamicExecutionSnapshotV1 | None:
        digest = self._idempotency_digest(scope_key, idempotency_key)
        with self._lock:
            execution_id = self._idempotency.get((scope_key, digest))
            if execution_id is None:
                return None
            record = self._records[execution_id]
            if record.request_sha256 != request_sha256:
                raise DynamicStateError("dynamic_idempotency_conflict")
            return self._snapshot(record)

    def create(
        self,
        *,
        scope_key: str,
        idempotency_key: str,
        request_sha256: str,
        initial_revision: DynamicPlanRevisionV1,
        now_ms: int,
    ) -> DynamicExecutionSnapshotV1:
        digest = self._idempotency_digest(scope_key, idempotency_key)
        revision_hash = dynamic_plan_revision_sha256(initial_revision)
        initial_budget = DynamicCumulativeBudgetV1(
            planner_interactions=1,
            plan_revisions=1,
            steps_accepted=len(initial_revision.steps),
        )
        self._assert_budget(initial_budget)
        with self._lock:
            prior_id = self._idempotency.get((scope_key, digest))
            if prior_id is not None:
                prior = self._records[prior_id]
                if prior.request_sha256 != request_sha256:
                    raise DynamicStateError("dynamic_idempotency_conflict")
                return self._snapshot(prior)
            record = _DynamicRecord(
                scope_key=scope_key,
                idempotency_digest=digest,
                request_sha256=request_sha256,
                revisions=(initial_revision,),
                active_revision_sha256=revision_hash,
                checkpoint_version=0,
                lease_owner=None,
                fencing_token=0,
                status="pending",
                budget=initial_budget,
                started_ms=now_ms,
                progress_signatures=(dynamic_steps_signature(initial_revision.steps),),
            )
            self._records[initial_revision.execution_id] = record
            self._idempotency[(scope_key, digest)] = initial_revision.execution_id
            return self._snapshot(record)

    def acquire_lease(
        self, execution_id: UUID, *, worker_id: str, force_takeover: bool = False
    ) -> DynamicLeaseV1:
        with self._lock:
            record = self._record(execution_id)
            if record.status in {"completed", "blocked", "needs_clarification"}:
                raise DynamicStateError("dynamic_execution_terminal")
            if record.lease_owner == worker_id:
                return DynamicLeaseV1(
                    execution_id=execution_id,
                    worker_id=worker_id,
                    fencing_token=record.fencing_token,
                )
            if record.lease_owner is not None and not force_takeover:
                raise DynamicStateError("dynamic_lease_unavailable")
            record.fencing_token += 1
            record.lease_owner = worker_id
            record.status = "running"
            record.checkpoint_version += 1
            return DynamicLeaseV1(
                execution_id=execution_id,
                worker_id=worker_id,
                fencing_token=record.fencing_token,
            )

    def release_lease(self, lease: DynamicLeaseV1) -> None:
        with self._lock:
            record = self._record(lease.execution_id)
            self._assert_lease(record, lease)
            record.lease_owner = None
            record.checkpoint_version += 1

    def snapshot(self, execution_id: UUID) -> DynamicExecutionSnapshotV1:
        with self._lock:
            return self._snapshot(self._record(execution_id))

    def active_revision(self, execution_id: UUID) -> DynamicPlanRevisionV1:
        with self._lock:
            record = self._record(execution_id)
            return record.revisions[-1]

    def revision_hashes(self, execution_id: UUID) -> tuple[str, ...]:
        with self._lock:
            record = self._record(execution_id)
            return tuple(dynamic_plan_revision_sha256(item) for item in record.revisions)

    def list_receipts(self, execution_id: UUID) -> tuple[PersistentStepReceipt, ...]:
        with self._lock:
            record = self._record(execution_id)
            return tuple(record.receipts[key] for key in record.completed_step_ids)

    def receipt(self, execution_id: UUID, step_id: str) -> PersistentStepReceipt | None:
        with self._lock:
            return self._record(execution_id).receipts.get(step_id)

    def save_observation(
        self,
        lease: DynamicLeaseV1,
        *,
        expected_checkpoint_version: int,
        observation,
    ) -> None:
        with self._lock:
            record = self._guard(lease, expected_checkpoint_version)
            self._assert_active(record, observation.active_revision_sha256)

    def charge_planner_interaction(
        self,
        lease: DynamicLeaseV1,
        *,
        expected_checkpoint_version: int,
        now_ms: int,
    ) -> DynamicExecutionSnapshotV1:
        with self._lock:
            record = self._guard(lease, expected_checkpoint_version)
            budget = self._next_budget(
                record, now_ms, planner_interactions=record.budget.planner_interactions + 1
            )
            record.budget = budget
            record.checkpoint_version += 1
            return self._snapshot(record)

    def start_step(
        self,
        lease: DynamicLeaseV1,
        *,
        active_revision_sha256: str,
        expected_checkpoint_version: int,
        step_id: str,
        now_ms: int,
        action_name: str | None = None,
        input_payload: dict | None = None,
        idempotency_token: str | None = None,
    ) -> tuple[DynamicExecutionSnapshotV1, bool]:
        with self._lock:
            record = self._guard(lease, expected_checkpoint_version)
            self._assert_active(record, active_revision_sha256)
            if step_id in record.receipts:
                return self._snapshot(record), False
            if step_id in record.in_flight:
                raise DynamicStateError("dynamic_outcome_ambiguous")
            if step_id in record.completed_step_ids:
                raise DynamicStateError("dynamic_step_replay")
            budget = self._next_budget(
                record, now_ms, tool_attempts=record.budget.tool_attempts + 1
            )
            record.budget = budget
            record.in_flight.add(step_id)
            record.checkpoint_version += 1
            return self._snapshot(record), True

    def finish_step(
        self,
        lease: DynamicLeaseV1,
        *,
        active_revision_sha256: str,
        expected_checkpoint_version: int,
        receipt: PersistentStepReceipt,
        now_ms: int,
    ) -> DynamicExecutionSnapshotV1:
        with self._lock:
            record = self._guard(lease, expected_checkpoint_version)
            self._assert_active(record, active_revision_sha256)
            if receipt.execution_id != lease.execution_id:
                raise DynamicStateError("dynamic_receipt_scope_mismatch")
            if receipt.step_id not in record.in_flight:
                raise DynamicStateError("dynamic_step_not_started")
            if receipt.status != "succeeded":
                raise DynamicStateError("dynamic_receipt_not_succeeded")
            if receipt.output is None or canonical_json_sha256(receipt.output) != receipt.output_sha256:
                raise DynamicStateError("dynamic_receipt_integrity_invalid")
            if receipt.step_id in record.receipts:
                raise DynamicStateError("dynamic_step_replay")
            budget = self._next_budget(
                record,
                now_ms,
                tool_executions=record.budget.tool_executions + 1,
            )
            record.budget = budget
            record.in_flight.remove(receipt.step_id)
            record.receipts[receipt.step_id] = receipt
            record.completed_step_ids += (receipt.step_id,)
            record.checkpoint_version += 1
            return self._snapshot(record)

    def activate_revision(
        self,
        lease: DynamicLeaseV1,
        *,
        expected_checkpoint_version: int,
        expected_active_revision_sha256: str,
        revision: DynamicPlanRevisionV1,
        now_ms: int,
    ) -> DynamicExecutionSnapshotV1:
        with self._lock:
            record = self._guard(lease, expected_checkpoint_version)
            self._assert_active(record, expected_active_revision_sha256)
            if record.in_flight:
                raise DynamicStateError("dynamic_step_in_flight")
            active = record.revisions[-1]
            if (
                revision.execution_id != lease.execution_id
                or revision.plan_id != active.plan_id
                or revision.project_id != active.project_id
                or revision.binding != active.binding
                or revision.normalized_sha256 != active.normalized_sha256
                or revision.authorization_version != active.authorization_version
                or revision.revision_number != active.revision_number + 1
                or revision.parent_revision_sha256 != record.active_revision_sha256
            ):
                raise DynamicStateError("dynamic_revision_mismatch")
            old_step_ids = {step.step_id for item in record.revisions for step in item.steps}
            if old_step_ids.intersection(step.step_id for step in revision.steps):
                raise DynamicStateError("dynamic_step_identity_reused")
            progress_signature = dynamic_steps_signature(revision.steps)
            if progress_signature in record.progress_signatures:
                raise DynamicStateError("dynamic_no_progress_loop")
            budget = self._next_budget(
                record,
                now_ms,
                replans=record.budget.replans + 1,
                plan_revisions=record.budget.plan_revisions + 1,
                steps_accepted=record.budget.steps_accepted + len(revision.steps),
            )
            record.budget = budget
            record.revisions += (revision,)
            record.progress_signatures += (progress_signature,)
            record.active_revision_sha256 = dynamic_plan_revision_sha256(revision)
            record.checkpoint_version += 1
            return self._snapshot(record)

    def fail_execution(
        self,
        lease: DynamicLeaseV1,
        *,
        expected_checkpoint_version: int,
        expected_active_revision_sha256: str,
        reason: str,
        now_ms: int,
    ) -> DynamicExecutionSnapshotV1:
        with self._lock:
            record = self._guard(lease, expected_checkpoint_version)
            self._assert_active(record, expected_active_revision_sha256)
            record.budget = self._next_budget(record, now_ms)
            record.in_flight.clear()
            record.status = "blocked"
            record.stop_reason = reason
            record.final_output = None
            record.lease_owner = None
            record.checkpoint_version += 1
            return self._snapshot(record)

    def finish_execution(
        self,
        lease: DynamicLeaseV1,
        *,
        expected_checkpoint_version: int,
        expected_active_revision_sha256: str,
        status: str,
        reason: str,
        final_output: dict[str, Any] | None,
        now_ms: int,
    ) -> DynamicExecutionSnapshotV1:
        if status not in {"completed", "blocked", "needs_clarification"}:
            raise ValueError("invalid dynamic terminal status")
        if (status == "completed") != (final_output is not None):
            raise ValueError("only completed dynamic execution has output")
        with self._lock:
            record = self._guard(lease, expected_checkpoint_version)
            self._assert_active(record, expected_active_revision_sha256)
            if record.in_flight:
                raise DynamicStateError("dynamic_step_in_flight")
            record.budget = self._next_budget(record, now_ms)
            record.status = status
            record.stop_reason = reason
            record.final_output = final_output
            record.lease_owner = None
            record.checkpoint_version += 1
            return self._snapshot(record)

    def _record(self, execution_id: UUID) -> _DynamicRecord:
        try:
            return self._records[execution_id]
        except KeyError:
            raise DynamicStateError("dynamic_execution_not_found") from None

    def _guard(
        self, lease: DynamicLeaseV1, expected_checkpoint_version: int
    ) -> _DynamicRecord:
        record = self._record(lease.execution_id)
        self._assert_lease(record, lease)
        if record.checkpoint_version != expected_checkpoint_version:
            raise DynamicStateError("dynamic_checkpoint_conflict")
        if record.status in {"completed", "blocked", "needs_clarification"}:
            raise DynamicStateError("dynamic_execution_terminal")
        return record

    @staticmethod
    def _assert_lease(record: _DynamicRecord, lease: DynamicLeaseV1) -> None:
        if (
            record.lease_owner != lease.worker_id
            or record.fencing_token != lease.fencing_token
        ):
            raise DynamicStateError("dynamic_stale_fence")

    @staticmethod
    def _assert_active(record: _DynamicRecord, revision_sha256: str) -> None:
        if record.active_revision_sha256 != revision_sha256:
            raise DynamicStateError("dynamic_inactive_plan")

    def _next_budget(self, record: _DynamicRecord, now_ms: int, **updates):
        if now_ms < record.started_ms:
            raise DynamicStateError("dynamic_clock_invalid")
        elapsed_ms = max(record.budget.elapsed_ms, now_ms - record.started_ms)
        if elapsed_ms > self.limits.max_elapsed_ms:
            raise DynamicStateError("dynamic_time_limit")
        values = record.budget.model_dump(mode="python")
        values.update(updates)
        values["elapsed_ms"] = elapsed_ms
        limit_pairs = (
            ("planner_interactions", self.limits.max_planner_interactions, "dynamic_planner_limit"),
            ("replans", self.limits.max_replans, "dynamic_replan_limit"),
            ("plan_revisions", self.limits.max_plan_revisions, "dynamic_revision_limit"),
            ("steps_accepted", self.limits.max_steps_accepted, "dynamic_step_limit"),
            ("tool_attempts", self.limits.max_tool_attempts, "dynamic_tool_attempt_limit"),
            ("tool_executions", self.limits.max_tool_executions, "dynamic_tool_execution_limit"),
        )
        for field_name, maximum, code in limit_pairs:
            if values[field_name] > maximum:
                raise DynamicStateError(code)
        budget = DynamicCumulativeBudgetV1(**values)
        if not budget.dominates(record.budget):
            raise DynamicStateError("dynamic_budget_regression")
        self._assert_budget(budget)
        return budget

    def _assert_budget(self, budget: DynamicCumulativeBudgetV1) -> None:
        limits = self.limits
        if budget.planner_interactions > limits.max_planner_interactions:
            raise DynamicStateError("dynamic_planner_limit")
        if budget.replans > limits.max_replans:
            raise DynamicStateError("dynamic_replan_limit")
        if budget.plan_revisions > limits.max_plan_revisions:
            raise DynamicStateError("dynamic_revision_limit")
        if budget.steps_accepted > limits.max_steps_accepted:
            raise DynamicStateError("dynamic_step_limit")
        if budget.tool_attempts > limits.max_tool_attempts:
            raise DynamicStateError("dynamic_tool_attempt_limit")
        if budget.tool_executions > limits.max_tool_executions:
            raise DynamicStateError("dynamic_tool_execution_limit")
        if budget.elapsed_ms > limits.max_elapsed_ms:
            raise DynamicStateError("dynamic_time_limit")

    @staticmethod
    def _snapshot(record: _DynamicRecord) -> DynamicExecutionSnapshotV1:
        return DynamicExecutionSnapshotV1(
            execution_id=record.revisions[0].execution_id,
            request_sha256=record.request_sha256,
            active_revision_number=record.revisions[-1].revision_number,
            active_revision_sha256=record.active_revision_sha256,
            checkpoint_version=record.checkpoint_version,
            lease_owner=record.lease_owner,
            fencing_token=record.fencing_token,
            status=record.status,
            budget=record.budget,
            completed_step_ids=record.completed_step_ids,
            final_output=record.final_output,
            stop_reason=record.stop_reason,
        )


__all__ = [
    "DynamicStateError",
    "InMemoryDynamicStateStore",
    "dynamic_plan_revision_sha256",
    "dynamic_steps_signature",
]
