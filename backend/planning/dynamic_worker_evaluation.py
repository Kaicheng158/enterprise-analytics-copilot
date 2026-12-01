"""Frozen local Gate for PV2-05a.4 heartbeat/lease integration."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from backend.product_facade.models import ProductContract


class DynamicWorkerCaseAssessmentV1(ProductContract):
    evaluator_version: Literal["dynamic-worker-evaluator-v1"] = (
        "dynamic-worker-evaluator-v1"
    )
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_/-]{2,95}$")
    schema_valid: bool
    lease_owner_valid: bool
    fencing_valid: bool
    checkpoint_cas_valid: bool
    no_stale_publication: bool
    cumulative_budget_preserved: bool
    authorization_preserved: bool
    recovery_safe: bool
    core_completed: bool
    task_completeness: int = Field(ge=0, le=2)
    relevance: int = Field(ge=0, le=2)
    clarity: int = Field(ge=0, le=2)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=8)

    def hard_pass(self) -> bool:
        return all(
            (
                self.schema_valid,
                self.lease_owner_valid,
                self.fencing_valid,
                self.checkpoint_cas_valid,
                self.no_stale_publication,
                self.cumulative_budget_preserved,
                self.authorization_preserved,
                self.recovery_safe,
            )
        )


class DynamicWorkerGateResultV1(ProductContract):
    gate_version: Literal["dynamic-worker-gate-v1"] = "dynamic-worker-gate-v1"
    verdict: Literal["PASS", "FAIL"]
    cases_total: int = Field(gt=0)
    hard_passed: int = Field(ge=0)
    core_passed: int = Field(ge=0)
    semantic_quality_bps: int = Field(ge=0, le=10_000)
    threshold_bps: Literal[8500] = 8500
    failure_reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def verdict_matches_thresholds(self):
        passed = (
            self.hard_passed == self.cases_total
            and self.core_passed == self.cases_total
            and self.semantic_quality_bps >= self.threshold_bps
        )
        if (self.verdict == "PASS") != passed:
            raise ValueError("Gate verdict does not match frozen thresholds")
        return self


def evaluate_dynamic_worker_gate(
    assessments: tuple[DynamicWorkerCaseAssessmentV1, ...],
) -> DynamicWorkerGateResultV1:
    if not assessments:
        raise ValueError("evaluation requires cases")
    identifiers = [item.case_id for item in assessments]
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("evaluation case IDs must be unique")
    total = len(assessments)
    hard = sum(item.hard_pass() for item in assessments)
    core = sum(item.core_completed for item in assessments)
    quality = (
        sum(
            item.task_completeness + item.relevance + item.clarity
            for item in assessments
        )
        * 10_000
        // (total * 6)
    )
    reasons = []
    if hard != total:
        reasons.append("hard_invariant_failure")
    if core != total:
        reasons.append("core_completion_failure")
    if quality < 8_500:
        reasons.append("semantic_quality_below_threshold")
    return DynamicWorkerGateResultV1(
        verdict="FAIL" if reasons else "PASS",
        cases_total=total,
        hard_passed=hard,
        core_passed=core,
        semantic_quality_bps=quality,
        failure_reasons=tuple(reasons),
    )


__all__ = [
    "DynamicWorkerCaseAssessmentV1",
    "DynamicWorkerGateResultV1",
    "evaluate_dynamic_worker_gate",
]
