"""Frozen PV2-05a.3 PostgreSQL persistence acceptance gate."""

from typing import Literal
from pydantic import Field, model_validator
from backend.product_facade.models import ProductContract


class DynamicPersistenceAssessment(ProductContract):
    evaluator_version: Literal["dynamic-persistence-evaluator-v1"] = "dynamic-persistence-evaluator-v1"
    case_id: str = Field(pattern=r"^[a-z][a-z0-9_/-]{2,95}$")
    schema_valid: bool
    durable_state_valid: bool
    cas_fencing_valid: bool
    receipt_integrity_valid: bool
    authorization_valid: bool
    budget_monotonic: bool
    no_duplicate_execution: bool
    core_completed: bool
    task_completeness: int = Field(ge=0, le=2)
    relevance: int = Field(ge=0, le=2)
    clarity: int = Field(ge=0, le=2)

    def hard_pass(self):
        return all((self.schema_valid,self.durable_state_valid,self.cas_fencing_valid,
                    self.receipt_integrity_valid,self.authorization_valid,
                    self.budget_monotonic,self.no_duplicate_execution))


class DynamicPersistenceGate(ProductContract):
    gate_version: Literal["dynamic-persistence-gate-v1"] = "dynamic-persistence-gate-v1"
    verdict: Literal["PASS","FAIL"]
    cases_total: int = Field(gt=0)
    hard_passed: int = Field(ge=0)
    core_passed: int = Field(ge=0)
    quality_bps: int = Field(ge=0, le=10000)
    threshold_bps: Literal[8500] = 8500

    @model_validator(mode="after")
    def consistent(self):
        passed=self.hard_passed==self.cases_total and self.core_passed==self.cases_total and self.quality_bps>=self.threshold_bps
        if (self.verdict=="PASS")!=passed: raise ValueError("persistence Gate verdict mismatch")
        return self


def evaluate_dynamic_persistence(items: tuple[DynamicPersistenceAssessment,...]):
    if not items or len({item.case_id for item in items})!=len(items): raise ValueError("unique cases required")
    total=len(items); hard=sum(item.hard_pass() for item in items); core=sum(item.core_completed for item in items)
    quality=sum(item.task_completeness+item.relevance+item.clarity for item in items)*10000//(total*6)
    return DynamicPersistenceGate(verdict="PASS" if hard==total and core==total and quality>=8500 else "FAIL",cases_total=total,hard_passed=hard,core_passed=core,quality_bps=quality)


__all__=["DynamicPersistenceAssessment","DynamicPersistenceGate","evaluate_dynamic_persistence"]
