"""Strict contracts for the offline bounded dynamic-planning foundation."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from backend.product_facade.models import DatasetRevisionBinding, ProductContract
from .result_reference_models import TypedResultReferenceV1


HEX_SHA256 = r"^[0-9a-f]{64}$"


class DynamicPlanningLimitsV1(ProductContract):
    limits_version: Literal["dynamic-planning-limits-v1"] = "dynamic-planning-limits-v1"
    max_planner_interactions: int = Field(default=3, ge=1, le=3)
    max_replans: int = Field(default=2, ge=0, le=2)
    max_plan_revisions: int = Field(default=3, ge=1, le=3)
    max_tool_attempts: int = Field(default=8, ge=1, le=8)
    max_tool_executions: int = Field(default=8, ge=1, le=8)
    max_steps_accepted: int = Field(default=10, ge=1, le=10)
    max_steps_per_revision: int = Field(default=4, ge=1, le=4)
    max_references_per_step: int = Field(default=4, ge=0, le=4)
    max_elapsed_ms: int = Field(default=60_000, ge=1, le=60_000)


class DynamicCumulativeBudgetV1(ProductContract):
    budget_version: Literal["dynamic-cumulative-budget-v1"] = (
        "dynamic-cumulative-budget-v1"
    )
    planner_interactions: int = Field(default=0, ge=0, le=3)
    replans: int = Field(default=0, ge=0, le=2)
    plan_revisions: int = Field(default=0, ge=0, le=3)
    steps_accepted: int = Field(default=0, ge=0, le=10)
    tool_attempts: int = Field(default=0, ge=0, le=8)
    tool_executions: int = Field(default=0, ge=0, le=8)
    elapsed_ms: int = Field(default=0, ge=0, le=60_000)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    estimated_cost_microusd: int = Field(default=0, ge=0)

    def dominates(self, prior: "DynamicCumulativeBudgetV1") -> bool:
        fields = (
            "planner_interactions",
            "replans",
            "plan_revisions",
            "steps_accepted",
            "tool_attempts",
            "tool_executions",
            "elapsed_ms",
            "input_tokens",
            "output_tokens",
            "estimated_cost_microusd",
        )
        return all(getattr(self, name) >= getattr(prior, name) for name in fields)


class DynamicResultBindingV1(ProductContract):
    binding_version: Literal["dynamic-result-binding-v1"] = "dynamic-result-binding-v1"
    reference: TypedResultReferenceV1
    target: Literal["filters[0].values[0]"] = "filters[0].values[0]"


class DynamicToolStepV1(ProductContract):
    step_version: Literal["dynamic-tool-step-v1"] = "dynamic-tool-step-v1"
    step_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    tool_name: Literal["rank_dataset_revision", "aggregate_dataset_revision"]
    arguments: dict[str, Any]
    depends_on: tuple[str, ...] = Field(default=(), max_length=4)
    result_bindings: tuple[DynamicResultBindingV1, ...] = Field(default=(), max_length=4)

    @field_validator("depends_on", mode="before")
    @classmethod
    def json_dependencies(cls, value):
        return tuple(value) if isinstance(value, list) else value

    @field_validator("result_bindings", mode="before")
    @classmethod
    def json_bindings(cls, value):
        return tuple(value) if isinstance(value, list) else value

    @model_validator(mode="after")
    def dynamic_shape_is_bounded(self):
        if len(self.depends_on) != len(set(self.depends_on)):
            raise ValueError("dynamic step dependencies must be unique")
        tokens = [item.reference.receipt_output_sha256 for item in self.result_bindings]
        if len(tokens) != len(set(tokens)):
            raise ValueError("dynamic result bindings must be unique")
        if self.result_bindings:
            if self.tool_name != "aggregate_dataset_revision":
                raise ValueError("v1 references may target only aggregate filters")
            filters = self.arguments.get("filters")
            if (
                not isinstance(filters, list)
                or not filters
                or not isinstance(filters[0], dict)
                or filters[0].get("values") != ["__typed_result_reference__"]
            ):
                raise ValueError("referenced filter requires the reserved placeholder")
        return self


class DynamicPlanRevisionV1(ProductContract):
    revision_version: Literal["dynamic-dataset-plan-revision-v1"] = (
        "dynamic-dataset-plan-revision-v1"
    )
    execution_id: UUID
    plan_id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    revision_number: int = Field(ge=1, le=3)
    parent_revision_sha256: str | None = Field(default=None, pattern=HEX_SHA256)
    project_id: UUID
    binding: DatasetRevisionBinding
    normalized_sha256: str = Field(pattern=HEX_SHA256)
    authorization_version: int = Field(gt=0)
    steps: tuple[DynamicToolStepV1, ...] = Field(min_length=1, max_length=4)

    @field_validator("steps", mode="before")
    @classmethod
    def json_steps(cls, value):
        return tuple(value) if isinstance(value, list) else value

    @model_validator(mode="after")
    def revision_is_coherent(self):
        identifiers = [step.step_id for step in self.steps]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("dynamic step IDs must be unique within a revision")
        if (self.revision_number == 1) != (self.parent_revision_sha256 is None):
            raise ValueError("only the first revision omits a parent")
        return self


class DynamicObservationReferenceV1(ProductContract):
    observation_reference_version: Literal["dynamic-observation-reference-v1"] = (
        "dynamic-observation-reference-v1"
    )
    reference_token: str = Field(pattern=HEX_SHA256)
    producer_step_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    kind: Literal["decimal", "integer", "text", "date", "boolean"]
    unit: str = Field(min_length=1, max_length=32)


class VerifiedDynamicObservationV1(ProductContract):
    observation_version: Literal["verified-dynamic-observation-v1"] = (
        "verified-dynamic-observation-v1"
    )
    execution_id: UUID
    active_revision_sha256: str = Field(pattern=HEX_SHA256)
    completed_step_ids: tuple[str, ...] = Field(max_length=10)
    references: tuple[DynamicObservationReferenceV1, ...] = Field(max_length=20)


class DynamicReplanDecisionV1(ProductContract):
    decision_version: Literal["dynamic-replan-decision-v1"] = (
        "dynamic-replan-decision-v1"
    )
    action: Literal["continue", "complete", "needs_clarification", "blocked"]
    new_steps: tuple[DynamicToolStepV1, ...] = Field(default=(), max_length=4)
    clarification_codes: tuple[str, ...] = Field(default=(), max_length=16)
    reason: str = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def action_shape_is_coherent(self):
        if self.action == "continue" and not self.new_steps:
            raise ValueError("continue requires new steps")
        if self.action != "continue" and self.new_steps:
            raise ValueError("terminal decisions cannot contain steps")
        if self.action == "needs_clarification" and not self.clarification_codes:
            raise ValueError("clarification decision requires consolidated codes")
        if self.action != "needs_clarification" and self.clarification_codes:
            raise ValueError("only clarification decisions contain codes")
        return self


class DynamicLeaseV1(ProductContract):
    lease_version: Literal["dynamic-offline-lease-v1"] = "dynamic-offline-lease-v1"
    execution_id: UUID
    worker_id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,127}$")
    fencing_token: int = Field(gt=0)


class DynamicExecutionSnapshotV1(ProductContract):
    snapshot_version: Literal["dynamic-execution-snapshot-v1"] = (
        "dynamic-execution-snapshot-v1"
    )
    execution_id: UUID
    request_sha256: str = Field(pattern=HEX_SHA256)
    active_revision_number: int = Field(ge=1, le=3)
    active_revision_sha256: str = Field(pattern=HEX_SHA256)
    checkpoint_version: int = Field(ge=0)
    lease_owner: str | None = None
    fencing_token: int = Field(ge=0)
    status: Literal[
        "pending", "running", "completed", "blocked", "needs_clarification"
    ]
    budget: DynamicCumulativeBudgetV1
    completed_step_ids: tuple[str, ...] = Field(max_length=10)
    final_output: dict[str, Any] | None = None
    stop_reason: str | None = Field(default=None, max_length=100)


class DynamicLoopResultV1(ProductContract):
    result_version: Literal["dynamic-loop-result-v1"] = "dynamic-loop-result-v1"
    execution: DynamicExecutionSnapshotV1
    plan_revision_hashes: tuple[str, ...] = Field(min_length=1, max_length=3)
    receipt_count: int = Field(ge=0, le=8)


__all__ = [name for name in globals() if name.startswith("Dynamic") or name.startswith("Verified")]
