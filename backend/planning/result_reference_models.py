"""Strict, provider-independent contracts for typed scalar result references."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from backend.product_facade.models import DatasetRevisionBinding, ProductContract


HEX_SHA256 = r"^[0-9a-f]{64}$"
ScalarKind = Literal["decimal", "integer", "text", "date", "boolean"]
ValueState = Literal["value", "null", "missing", "failed"]


class ResultSelectorV1(ProductContract):
    """Allowlisted selector for one scalar Dataset Tool Result cell."""

    selector_version: Literal["dataset-result-cell-selector-v1"] = (
        "dataset-result-cell-selector-v1"
    )
    row_index: int = Field(ge=0, le=199)
    section: Literal["dimensions", "measures"]
    key: str = Field(min_length=1, max_length=128)

    @field_validator("key")
    @classmethod
    def safe_key(cls, value: str) -> str:
        if value != value.strip() or any(ord(character) < 32 for character in value):
            raise ValueError("invalid result selector key")
        return value


class TypedResultReferenceV1(ProductContract):
    """Server-created pointer to one verified scalar in a prior Receipt."""

    reference_version: Literal["typed-result-ref-v1"] = "typed-result-ref-v1"
    execution_id: UUID
    project_id: UUID
    binding: DatasetRevisionBinding
    normalized_sha256: str = Field(pattern=HEX_SHA256)
    authorization_version: int = Field(gt=0)
    producer_step_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    receipt_output_sha256: str = Field(pattern=HEX_SHA256)
    selector: ResultSelectorV1
    expected_kind: ScalarKind
    expected_unit: str = Field(min_length=1, max_length=32)
    source_manifest_sha256: str = Field(pattern=HEX_SHA256)
    nullable: bool = False
    failure_semantics: Literal[
        "required", "optional", "clarify_on_null", "block_on_null"
    ] = "required"

    @field_validator("expected_unit")
    @classmethod
    def safe_unit(cls, value: str) -> str:
        if value != value.strip() or any(ord(character) < 32 for character in value):
            raise ValueError("invalid expected unit")
        return value


class ResultReferenceAuthorizationContextV1(ProductContract):
    """Trusted current scope supplied by server authorization/lifecycle checks."""

    context_version: Literal["result-reference-context-v1"] = (
        "result-reference-context-v1"
    )
    execution_id: UUID
    project_id: UUID
    binding: DatasetRevisionBinding
    normalized_sha256: str = Field(pattern=HEX_SHA256)
    authorization_version: int = Field(gt=0)
    authorized: bool
    revision_state: Literal["ready", "expired", "deleting", "deleted", "corrupted"]


class TypedResultResolutionV1(ProductContract):
    """Deterministic resolution outcome; never executes or retries a Tool."""

    resolution_version: Literal["typed-result-resolution-v1"] = (
        "typed-result-resolution-v1"
    )
    reference_sha256: str = Field(pattern=HEX_SHA256)
    execution_id: UUID
    producer_step_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    receipt_output_sha256: str = Field(pattern=HEX_SHA256)
    source_manifest_sha256: str | None = Field(default=None, pattern=HEX_SHA256)
    receipt_verified: bool
    source_verified: bool
    value_state: ValueState
    action: Literal["materialize", "materialize_null", "omit", "clarify", "block"]
    kind: ScalarKind | None = None
    value: str | None = Field(default=None, max_length=4096)
    unit: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def state_is_coherent(self):
        if self.value_state == "value":
            if (
                self.action != "materialize"
                or None in (self.kind, self.value, self.unit, self.source_manifest_sha256)
                or not self.receipt_verified
                or not self.source_verified
            ):
                raise ValueError("value resolution requires a typed materialized scalar")
        elif self.value_state == "null":
            if (
                self.value is not None
                or self.kind is None
                or self.unit is None
                or self.source_manifest_sha256 is None
                or not self.receipt_verified
                or not self.source_verified
            ):
                raise ValueError("null resolution retains declared type and unit only")
            if self.action not in {"materialize_null", "omit", "clarify", "block"}:
                raise ValueError("invalid null resolution action")
        else:
            if self.value is not None or self.kind is not None or self.unit is not None:
                raise ValueError("missing/failed resolution cannot contain a scalar")
            if self.action not in {"omit", "clarify", "block"}:
                raise ValueError("invalid unavailable resolution action")
            if self.value_state == "failed" and (
                self.receipt_verified
                or self.source_verified
                or self.source_manifest_sha256 is not None
            ):
                raise ValueError("failed resolution cannot claim verified evidence")
            if self.value_state == "missing" and (
                not self.receipt_verified
                or not self.source_verified
                or self.source_manifest_sha256 is None
            ):
                raise ValueError("missing resolution requires verified output and sources")
        return self


class ResultReferenceResolutionError(RuntimeError):
    """Content-free failure safe for callers and tests."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


__all__ = [
    "ResultReferenceAuthorizationContextV1",
    "ResultReferenceResolutionError",
    "ResultSelectorV1",
    "TypedResultReferenceV1",
    "TypedResultResolutionV1",
]
