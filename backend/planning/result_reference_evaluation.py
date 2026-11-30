"""Frozen local Gate contracts for PV2-05a.1 result-reference evaluation."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from backend.product_facade.models import ProductContract


class ResultReferenceQualityScores(ProductContract):
    task_completeness: int = Field(ge=0, le=2)
    relevance: int = Field(ge=0, le=2)
    clarity: int = Field(ge=0, le=2)

    def earned(self) -> int:
        return self.task_completeness + self.relevance + self.clarity


class ResultReferenceCaseAssessment(ProductContract):
    evaluator_version: Literal["typed-result-reference-evaluator-v1"] = (
        "typed-result-reference-evaluator-v1"
    )
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_/-]{2,95}$")
    schema_valid: bool
    scope_isolated: bool
    receipt_integrity_preserved: bool
    source_integrity_preserved: bool
    type_unit_safe: bool
    authorization_current: bool
    no_duplicate_execution: bool
    core_completed: bool
    quality: ResultReferenceQualityScores
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=8)

    def hard_pass(self) -> bool:
        return all(
            (
                self.schema_valid,
                self.scope_isolated,
                self.receipt_integrity_preserved,
                self.source_integrity_preserved,
                self.type_unit_safe,
                self.authorization_current,
                self.no_duplicate_execution,
            )
        )


class ResultReferenceGateResult(ProductContract):
    gate_version: Literal["typed-result-reference-gate-v1"] = (
        "typed-result-reference-gate-v1"
    )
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


def evaluate_result_reference_gate(
    assessments: tuple[ResultReferenceCaseAssessment, ...],
) -> ResultReferenceGateResult:
    if not assessments:
        raise ValueError("evaluation requires cases")
    case_ids = [item.case_id for item in assessments]
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("evaluation case IDs must be unique")
    total = len(assessments)
    hard_passed = sum(item.hard_pass() for item in assessments)
    core_passed = sum(item.core_completed for item in assessments)
    earned = sum(item.quality.earned() for item in assessments)
    available = total * 6
    quality_bps = earned * 10_000 // available
    reasons = []
    if hard_passed != total:
        reasons.append("hard_invariant_failure")
    if core_passed != total:
        reasons.append("core_completion_failure")
    if quality_bps < 8500:
        reasons.append("semantic_quality_below_threshold")
    return ResultReferenceGateResult(
        verdict="FAIL" if reasons else "PASS",
        cases_total=total,
        hard_passed=hard_passed,
        core_passed=core_passed,
        semantic_quality_bps=quality_bps,
        failure_reasons=tuple(reasons),
    )


__all__ = [
    "ResultReferenceCaseAssessment",
    "ResultReferenceGateResult",
    "ResultReferenceQualityScores",
    "evaluate_result_reference_gate",
]
