"""Offline bounded Plan -> Execute -> Observe -> Replan controller.

The controller composes existing server-owned ToolExecutor and durable Receipt
contracts.  It deliberately uses the isolated in-memory CAS/fencing adapter;
it adds no route, feature flag, migration, model call, or production runtime.
"""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from typing import Callable, Protocol
from uuid import UUID, uuid4

from pydantic import ValidationError

from backend.datasets.analysis_models import DatasetToolResult
from backend.planning.checkpoint_models import PersistentStepReceipt
from backend.planning.checkpoint_store import canonical_json_sha256
from backend.planning.result_reference_models import (
    ResultReferenceAuthorizationContextV1,
    ResultReferenceResolutionError,
    ResultSelectorV1,
    TypedResultReferenceV1,
)
from backend.planning.result_reference_resolver import (
    TypedResultReferenceResolver,
    build_typed_result_reference,
)
from backend.tools.executor import ToolExecutor
from backend.tools.models import ToolCall, ToolExecutionContext

from .dynamic_models import (
    DynamicLoopResultV1,
    DynamicPlanRevisionV1,
    DynamicReplanDecisionV1,
    DynamicResultBindingV1,
    DynamicToolStepV1,
    VerifiedDynamicObservationV1,
    DynamicObservationReferenceV1,
)
from .dynamic_state import (
    DynamicStateError,
    InMemoryDynamicStateStore,
    dynamic_plan_revision_sha256,
)


class DynamicPlanner(Protocol):
    def initial_steps(self, *, question: str, context: ResultReferenceAuthorizationContextV1) -> tuple[DynamicToolStepV1, ...]: ...

    def decide(
        self,
        *,
        question: str,
        revision: DynamicPlanRevisionV1,
        observation: VerifiedDynamicObservationV1,
        references: tuple[TypedResultReferenceV1, ...],
    ) -> DynamicReplanDecisionV1: ...


class FakeTwoStagePlanner:
    """Deterministic learning provider: rank, then aggregate the top region."""

    def __init__(self):
        self.interactions = 0

    def initial_steps(self, *, question, context):
        self.interactions += 1
        return (
            DynamicToolStepV1(
                step_id="rank_regions",
                tool_name="rank_dataset_revision",
                arguments={
                    "binding": context.binding.model_dump(mode="json"),
                    "table_index": 1,
                    "filters": [],
                    "dimension": "region",
                    "measure": "revenue",
                    "aggregation": "sum",
                    "direction": "highest",
                    "limit": 1,
                },
            ),
        )

    def decide(self, *, question, revision, observation, references):
        self.interactions += 1
        if revision.revision_number == 1:
            if len(references) != 1:
                return DynamicReplanDecisionV1(action="blocked", reason="verified_reference_missing")
            return DynamicReplanDecisionV1(
                action="continue",
                reason="drill_down_verified_top_region",
                new_steps=(
                    DynamicToolStepV1(
                        step_id="aggregate_top_region",
                        tool_name="aggregate_dataset_revision",
                        arguments={
                            "binding": revision.binding.model_dump(mode="json"),
                            "table_index": 1,
                            "filters": [{"field": "region", "operator": "eq", "values": ["__typed_result_reference__"]}],
                            "group_by": [],
                            "aggregations": [{"result_id": "total_revenue", "function": "sum", "field": "revenue"}],
                            "sort": [],
                            "limit": 1,
                        },
                        depends_on=("rank_regions",),
                        result_bindings=(DynamicResultBindingV1(reference=references[0]),),
                    ),
                ),
            )
        return DynamicReplanDecisionV1(action="complete", reason="requested_analysis_complete")


class InjectedCrash(RuntimeError):
    pass


class BoundedDynamicPlanningController:
    def __init__(
        self,
        *,
        planner: DynamicPlanner,
        executor: ToolExecutor,
        state: InMemoryDynamicStateStore,
        authorization_context: Callable[[UUID], ResultReferenceAuthorizationContextV1],
        principal: str,
        clock_ms: Callable[[], int],
    ):
        self.planner = planner
        self.executor = executor
        self.state = state
        self.authorization_context = authorization_context
        self.principal = principal
        self.clock_ms = clock_ms
        self.resolver = TypedResultReferenceResolver()

    def submit(self, *, question: str, scope_key: str, idempotency_key: str):
        execution_id = uuid4()
        context = self.authorization_context(execution_id)
        if (
            context.execution_id != execution_id
            or not context.authorized
            or context.revision_state != "ready"
        ):
            raise DynamicStateError("dynamic_not_authorized")
        request_hash = canonical_json_sha256({
            "question": question,
            "project_id": str(context.project_id),
            "binding": context.binding.model_dump(mode="json"),
            "normalized_sha256": context.normalized_sha256,
            "authorization_version": context.authorization_version,
        })
        existing = self.state.find_idempotent(
            scope_key=scope_key,
            idempotency_key=idempotency_key,
            request_sha256=request_hash,
        )
        if existing is not None:
            return existing
        bound_context = context
        revision = DynamicPlanRevisionV1(
            execution_id=execution_id,
            plan_id=f"dynamic-{execution_id.hex[:12]}",
            revision_number=1,
            project_id=bound_context.project_id,
            binding=bound_context.binding,
            normalized_sha256=bound_context.normalized_sha256,
            authorization_version=bound_context.authorization_version,
            steps=self.planner.initial_steps(question=question, context=bound_context),
        )
        return self.state.create(
            scope_key=scope_key,
            idempotency_key=idempotency_key,
            request_sha256=request_hash,
            initial_revision=revision,
            now_ms=self.clock_ms(),
        )

    def run(self, execution_id: UUID, *, question: str, worker_id: str, force_takeover: bool = False, crash_after_receipts: int | None = None):
        lease = self.state.acquire_lease(execution_id, worker_id=worker_id, force_takeover=force_takeover)
        # Direct callers have no background heartbeat. Check time only at
        # authorized progress boundaries, never retry the underlying action.
        factory = getattr(self.state, "progress_heartbeat", None)
        pulse = factory(lease) if factory is not None else lambda snapshot: None
        receipts_finished = 0
        while True:
            snapshot = self.state.snapshot(execution_id)
            revision = self.state.active_revision(execution_id)
            revision_hash = dynamic_plan_revision_sha256(revision)
            context = self._current_context(execution_id, revision)
            if not self._authorization_is_current(context, revision):
                return self._stop(lease, revision_hash, "dynamic_authorization_changed")

            for step in revision.steps:
                existing_receipt = self.state.receipt(execution_id, step.step_id)
                if existing_receipt is not None:
                    if existing_receipt.status == "succeeded":
                        continue
                    return self._stop(lease, revision_hash, "dynamic_outcome_ambiguous")
                if any(dep not in snapshot.completed_step_ids for dep in step.depends_on):
                    return self._stop(lease, revision_hash, "dynamic_dependency_incomplete")
                try:
                    arguments = self._materialize(step, context)
                except DynamicStateError as error:
                    return self._stop(lease, revision_hash, error.code)
                step_token = sha256(f"{execution_id}:{step.step_id}".encode()).hexdigest()
                snapshot, should_execute = self.state.start_step(
                    lease,
                    active_revision_sha256=revision_hash,
                    expected_checkpoint_version=snapshot.checkpoint_version,
                    step_id=step.step_id,
                    now_ms=self.clock_ms(),
                    action_name=step.tool_name,
                    input_payload=arguments,
                    idempotency_token=step_token,
                )
                if not should_execute:
                    continue
                pulse(snapshot)
                result = self.executor.execute(
                    ToolCall(name=step.tool_name, arguments=arguments),
                    ToolExecutionContext(principal=self.principal, correlation_id=f"dynamic-{execution_id.hex}-{step.step_id}"),
                )
                if result.status != "success" or result.output is None:
                    return self._stop(lease, revision_hash, result.error.code if result.error else "dynamic_tool_failed", snapshot.checkpoint_version)
                try:
                    self._validate_tool_output_scope(result.output, context)
                except DynamicStateError as error:
                    return self._stop(lease, revision_hash, error.code, snapshot.checkpoint_version)
                if not self._authorization_is_current(self._current_context(execution_id, revision), revision):
                    return self._stop(lease, revision_hash, "dynamic_authorization_changed", snapshot.checkpoint_version)
                # Receipt start and finish must use the same clock domain.
                store_clock = getattr(self.state, "clock", None)
                now = store_clock() if store_clock is not None else datetime.now(timezone.utc)
                receipt = PersistentStepReceipt(
                    execution_id=execution_id,
                    step_id=step.step_id,
                    action_name=step.tool_name,
                    idempotency_token=step_token,
                    input_sha256=canonical_json_sha256(arguments),
                    status="succeeded",
                    output=result.output,
                    output_sha256=canonical_json_sha256(result.output),
                    tool_call_id=result.call_id,
                    started_at=now,
                    finished_at=now,
                )
                snapshot = self.state.finish_step(
                    lease,
                    active_revision_sha256=revision_hash,
                    expected_checkpoint_version=snapshot.checkpoint_version,
                    receipt=receipt,
                    now_ms=self.clock_ms(),
                )
                receipts_finished += 1
                if crash_after_receipts == receipts_finished:
                    raise InjectedCrash("synthetic_crash_after_durable_receipt")

            references = self._references_for_revision(execution_id, revision)
            observation = VerifiedDynamicObservationV1(
                execution_id=execution_id,
                active_revision_sha256=revision_hash,
                completed_step_ids=self.state.snapshot(execution_id).completed_step_ids,
                references=tuple(
                    DynamicObservationReferenceV1(
                        reference_token=canonical_json_sha256(ref.model_dump(mode="json")),
                        producer_step_id=ref.producer_step_id,
                        kind=ref.expected_kind,
                        unit=ref.expected_unit,
                    ) for ref in references
                ),
            )
            save_observation = getattr(self.state, "save_observation", None)
            if save_observation is not None:
                save_observation(
                    lease,
                    expected_checkpoint_version=self.state.snapshot(execution_id).checkpoint_version,
                    observation=observation,
                )
            snapshot = self.state.charge_planner_interaction(
                lease,
                expected_checkpoint_version=self.state.snapshot(execution_id).checkpoint_version,
                now_ms=self.clock_ms(),
            )
            pulse(snapshot)
            decision = self.planner.decide(question=question, revision=revision, observation=observation, references=references)
            # A durable Planner may atomically reserve/settle a call Checkpoint.
            snapshot = self.state.snapshot(execution_id)
            if not self._authorization_is_current(self._current_context(execution_id, revision), revision):
                return self._stop(lease, revision_hash, "dynamic_authorization_changed", snapshot.checkpoint_version)
            pulse(snapshot)
            if decision.action == "continue":
                next_revision = DynamicPlanRevisionV1(
                    execution_id=execution_id,
                    plan_id=revision.plan_id,
                    revision_number=revision.revision_number + 1,
                    parent_revision_sha256=revision_hash,
                    project_id=revision.project_id,
                    binding=revision.binding,
                    normalized_sha256=revision.normalized_sha256,
                    authorization_version=revision.authorization_version,
                    steps=decision.new_steps,
                )
                self.state.activate_revision(
                    lease,
                    expected_checkpoint_version=snapshot.checkpoint_version,
                    expected_active_revision_sha256=revision_hash,
                    revision=next_revision,
                    now_ms=self.clock_ms(),
                )
                continue
            if decision.action == "complete":
                final_receipts = self.state.list_receipts(execution_id)
                final_output = final_receipts[-1].output if final_receipts else {}
                terminal = self.state.finish_execution(
                    lease,
                    expected_checkpoint_version=snapshot.checkpoint_version,
                    expected_active_revision_sha256=revision_hash,
                    status="completed",
                    reason=decision.reason,
                    final_output=final_output,
                    now_ms=self.clock_ms(),
                )
            else:
                terminal = self.state.finish_execution(
                    lease,
                    expected_checkpoint_version=snapshot.checkpoint_version,
                    expected_active_revision_sha256=revision_hash,
                    status="needs_clarification" if decision.action == "needs_clarification" else "blocked",
                    reason=decision.reason,
                    final_output=None,
                    now_ms=self.clock_ms(),
                )
            return DynamicLoopResultV1(
                execution=terminal,
                plan_revision_hashes=self.state.revision_hashes(execution_id),
                receipt_count=len(self.state.list_receipts(execution_id)),
            )

    def _current_context(self, execution_id, revision):
        return self.authorization_context(execution_id)

    @staticmethod
    def _authorization_is_current(context, revision):
        return not (
            not context.authorized
            or context.revision_state != "ready"
            or context.execution_id != revision.execution_id
            or context.project_id != revision.project_id
            or context.binding != revision.binding
            or context.normalized_sha256 != revision.normalized_sha256
            or context.authorization_version != revision.authorization_version
        )

    def _references_for_revision(self, execution_id, revision):
        if revision.revision_number != 1:
            return ()
        receipt = self.state.receipt(execution_id, "rank_regions")
        if receipt is None:
            return ()
        context = self._current_context(execution_id, revision)
        return (
            build_typed_result_reference(
                context=context,
                receipt=receipt,
                selector=ResultSelectorV1(row_index=0, section="dimensions", key="region"),
                expected_kind="text",
                expected_unit="unitless",
            ),
        )

    def _materialize(self, step, context):
        arguments = {key: value for key, value in step.arguments.items()}
        if not step.result_bindings:
            return arguments
        filters = [dict(item) for item in arguments.get("filters", [])]
        arguments["filters"] = filters
        for binding in step.result_bindings:
            receipt = self.state.receipt(context.execution_id, binding.reference.producer_step_id)
            if receipt is None:
                raise DynamicStateError("dynamic_reference_receipt_missing")
            try:
                resolution = self.resolver.resolve(binding.reference, context=context, receipt=receipt)
            except ResultReferenceResolutionError as error:
                raise DynamicStateError(error.code) from None
            if resolution.action != "materialize" or resolution.value is None:
                raise DynamicStateError(f"dynamic_reference_{resolution.action}")
            filters[0]["values"] = [resolution.value]
        return arguments

    @staticmethod
    def _validate_tool_output_scope(output, context):
        try:
            result = DatasetToolResult.model_validate_json(
                json.dumps(output, ensure_ascii=False, sort_keys=True)
            )
        except ValidationError:
            raise DynamicStateError("dynamic_tool_output_invalid") from None
        if (
            result.project_id != context.project_id
            or result.asset_id != context.binding.asset_id
            or result.asset_revision_id != context.binding.asset_revision_id
            or result.dataset_revision_id != context.binding.dataset_revision_id
            or any(
                source.project_id != context.project_id
                or source.asset_id != context.binding.asset_id
                or source.asset_revision_id != context.binding.asset_revision_id
                or source.dataset_revision_id != context.binding.dataset_revision_id
                or source.normalized_sha256 != context.normalized_sha256
                for source in result.sources
            )
        ):
            raise DynamicStateError("dynamic_tool_output_scope_mismatch")

    def _stop(self, lease, revision_hash, reason, checkpoint_version=None):
        snapshot = self.state.snapshot(lease.execution_id)
        terminal = self.state.fail_execution(
            lease,
            expected_checkpoint_version=snapshot.checkpoint_version if checkpoint_version is None else checkpoint_version,
            expected_active_revision_sha256=revision_hash,
            reason=reason,
            now_ms=self.clock_ms(),
        )
        return DynamicLoopResultV1(
            execution=terminal,
            plan_revision_hashes=self.state.revision_hashes(lease.execution_id),
            receipt_count=len(self.state.list_receipts(lease.execution_id)),
        )


__all__ = [
    "BoundedDynamicPlanningController",
    "DynamicPlanner",
    "FakeTwoStagePlanner",
    "InjectedCrash",
]
