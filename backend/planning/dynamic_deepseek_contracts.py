"""Untrusted dynamic-planner Draft contract; never grants execution authority."""

from typing import Any, Literal
import re

from pydantic import Field, field_validator, model_validator

from backend.tools.models import StrictModel


class DynamicDraftStepV1(StrictModel):
    step_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    tool_name: Literal["rank_dataset_revision", "aggregate_dataset_revision"]
    arguments: dict[str, Any]
    depends_on: tuple[str, ...] = Field(default=(), max_length=4)
    reference_token: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @field_validator("depends_on", mode="before")
    @classmethod
    def json_array(cls, value):
        return tuple(value) if isinstance(value, list) else value

    @model_validator(mode="after")
    def server_authority_is_absent(self):
        if "binding" in self.arguments:
            raise ValueError("binding is server owned")
        if self.step_id in self.depends_on or len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("invalid dependencies")
        if self.reference_token and self.tool_name != "aggregate_dataset_revision":
            raise ValueError("unsupported reference consumer")
        return self


class DynamicPlannerDraftV1(StrictModel):
    version: Literal["dynamic-deepseek-draft-v1"] = "dynamic-deepseek-draft-v1"
    phase: Literal["initial", "replan"]
    action: Literal["plan", "continue", "complete", "needs_clarification", "blocked"]
    steps: tuple[DynamicDraftStepV1, ...] = Field(default=(), max_length=4)
    clarification_codes: tuple[str, ...] = Field(default=(), max_length=8)
    reason_code: str = Field(pattern=r"^[a-z][a-z0-9_]{0,79}$")

    @field_validator("clarification_codes")
    @classmethod
    def safe_codes(cls, values):
        if len(set(values)) != len(values) or any(
            not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", value) for value in values
        ):
            raise ValueError("invalid clarification code")
        return values

    @field_validator("steps", "clarification_codes", mode="before")
    @classmethod
    def json_array(cls, value):
        return tuple(value) if isinstance(value, list) else value

    @model_validator(mode="after")
    def coherent_phase(self):
        allowed = {"plan", "needs_clarification", "blocked"} if self.phase == "initial" else {"continue", "complete", "needs_clarification", "blocked"}
        if self.action not in allowed:
            raise ValueError("invalid phase action")
        if bool(self.steps) != (self.action in {"plan", "continue"}):
            raise ValueError("invalid action steps")
        if bool(self.clarification_codes) != (self.action == "needs_clarification"):
            raise ValueError("invalid clarification action")
        if len({step.step_id for step in self.steps}) != len(self.steps):
            raise ValueError("duplicate step identity")
        if self.phase == "initial" and any(step.reference_token for step in self.steps):
            raise ValueError("initial plan cannot reference unexecuted results")
        return self
