"""Frozen local Evaluation Gate for PV2-05a.2 bounded dynamic planning."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from backend.product_facade.models import ProductContract


class DynamicPlanningQualityScores(ProductContract):
    task_completeness: int = Field(ge=0, le=2)
    relevance: int = Field(ge=0, le=2)
    clarity: int = Field(ge=0, le=2)

    def earned(self) -> int:
        return self.task_completeness + self.relevance + self.clarity


class DynamicPlanningCaseAssessment(ProductContract):
    evaluator_version: Literal["bounded-dynamic-planning-evaluator-v1"] = "bounded-dynamic-planning-evaluator-v1"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_/-]{2,95}$")
    schema_valid: bool
    authorization_preserved: bool
    reference_integrity_preserved: bool
    revision_cas_preserved: bool
    fencing_preserved: bool
    cumulative_budget_preserved: bool
    no_duplicate_execution: bool
    terminal_condition_preserved: bool
    core_completed: bool
    quality: DynamicPlanningQualityScores
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=8)

    def hard_pass(self) -> bool:
        return all((
            self.schema_valid,
            self.authorization_preserved,
            self.reference_integrity_preserved,
            self.revision_cas_preserved,
            self.fencing_preserved,
            self.cumulative_budget_preserved,
            self.no_duplicate_execution,
            self.terminal_condition_preserved,
        ))


class DynamicPlanningGateResult(ProductContract):
    gate_version: Literal["bounded-dynamic-planning-gate-v1"] = "bounded-dynamic-planning-gate-v1"
    verdict: Literal["PASS", "FAIL"]
    cases_total: int = Field(gt=0)
    hard_passed: int = Field(ge=0)
    core_passed: int = Field(ge=0)
    semantic_quality_bps: int = Field(ge=0, le=10_000)
    threshold_bps: Literal[8500] = 8500
    failure_reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def verdict_is_consistent(self):
        passed = (
            self.hard_passed == self.cases_total
            and self.core_passed == self.cases_total
            and self.semantic_quality_bps >= self.threshold_bps
        )
        if (self.verdict == "PASS") != passed:
            raise ValueError("Gate verdict does not match frozen thresholds")
        return self


def evaluate_dynamic_planning_gate(assessments: tuple[DynamicPlanningCaseAssessment, ...]) -> DynamicPlanningGateResult:
    if not assessments:
        raise ValueError("evaluation requires cases")
    ids = [item.case_id for item in assessments]
    if len(ids) != len(set(ids)):
        raise ValueError("evaluation case IDs must be unique")
    total = len(assessments)
    hard = sum(item.hard_pass() for item in assessments)
    core = sum(item.core_completed for item in assessments)
    quality = sum(item.quality.earned() for item in assessments) * 10_000 // (total * 6)
    reasons = []
    if hard != total: reasons.append("hard_invariant_failure")
    if core != total: reasons.append("core_completion_failure")
    if quality < 8500: reasons.append("semantic_quality_below_threshold")
    return DynamicPlanningGateResult(
        verdict="FAIL" if reasons else "PASS",
        cases_total=total,
        hard_passed=hard,
        core_passed=core,
        semantic_quality_bps=quality,
        failure_reasons=tuple(reasons),
    )


__all__ = [
    "DynamicPlanningCaseAssessment",
    "DynamicPlanningGateResult",
    "DynamicPlanningQualityScores",
    "evaluate_dynamic_planning_gate",
]
