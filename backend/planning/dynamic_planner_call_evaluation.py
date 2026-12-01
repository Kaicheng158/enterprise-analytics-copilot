"""Frozen PV2-05a.5 Planner-call persistence acceptance gate."""

from typing import Literal

from pydantic import Field, model_validator

from backend.product_facade.models import ProductContract


class PlannerCallPersistenceAssessment(ProductContract):
    evaluator_version: Literal["dynamic-planner-call-evaluator-v1"] = "dynamic-planner-call-evaluator-v1"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_/-]{2,95}$")
    schema_valid: bool
    identity_deduplicated: bool
    budget_reserved_before_call: bool
    checkpoint_atomic: bool
    cas_fencing_valid: bool
    evidence_integrity_valid: bool
    ambiguous_not_retried: bool
    authorization_valid: bool
    core_completed: bool
    task_completeness: int = Field(ge=0, le=2)
    relevance: int = Field(ge=0, le=2)
    clarity: int = Field(ge=0, le=2)

    def hard_pass(self) -> bool:
        return all((
            self.schema_valid,
            self.identity_deduplicated,
            self.budget_reserved_before_call,
            self.checkpoint_atomic,
            self.cas_fencing_valid,
            self.evidence_integrity_valid,
            self.ambiguous_not_retried,
            self.authorization_valid,
        ))


class PlannerCallPersistenceGate(ProductContract):
    gate_version: Literal["dynamic-planner-call-gate-v1"] = "dynamic-planner-call-gate-v1"
    verdict: Literal["PASS", "FAIL"]
    cases_total: int = Field(gt=0)
    hard_passed: int = Field(ge=0)
    core_passed: int = Field(ge=0)
    quality_bps: int = Field(ge=0, le=10_000)
    threshold_bps: Literal[8500] = 8500

    @model_validator(mode="after")
    def consistent(self):
        passed = (
            self.hard_passed == self.cases_total
            and self.core_passed == self.cases_total
            and self.quality_bps >= self.threshold_bps
        )
        if (self.verdict == "PASS") != passed:
            raise ValueError("Planner-call persistence Gate verdict mismatch")
        return self


def evaluate_planner_call_persistence(
    items: tuple[PlannerCallPersistenceAssessment, ...],
) -> PlannerCallPersistenceGate:
    if not items or len({item.case_id for item in items}) != len(items):
        raise ValueError("unique Planner-call cases required")
    total = len(items)
    hard = sum(item.hard_pass() for item in items)
    core = sum(item.core_completed for item in items)
    quality = sum(
        item.task_completeness + item.relevance + item.clarity for item in items
    ) * 10_000 // (total * 6)
    return PlannerCallPersistenceGate(
        verdict="PASS" if hard == total and core == total and quality >= 8500 else "FAIL",
        cases_total=total,
        hard_passed=hard,
        core_passed=core,
        quality_bps=quality,
    )


__all__ = [
    "PlannerCallPersistenceAssessment",
    "PlannerCallPersistenceGate",
    "evaluate_planner_call_persistence",
]
