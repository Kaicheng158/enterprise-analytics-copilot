"""Pure offline resolver for Receipt-backed typed scalar references."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import json
import re
from typing import Literal

from pydantic import ValidationError

from backend.datasets.analysis_models import DatasetResultValue, DatasetToolResult

from .checkpoint_models import PersistentStepReceipt
from .checkpoint_store import canonical_json_sha256
from .result_reference_models import (
    ResultReferenceAuthorizationContextV1,
    ResultReferenceResolutionError,
    ResultSelectorV1,
    ScalarKind,
    TypedResultReferenceV1,
    TypedResultResolutionV1,
)


INTEGER_RE = re.compile(r"^-?(0|[1-9][0-9]*)$")
DECIMAL_RE = re.compile(r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$")


def dataset_source_manifest_sha256(result: DatasetToolResult) -> str:
    """Hash the exact ordered source manifest already carried by the Tool Result."""

    return canonical_json_sha256(
        [item.model_dump(mode="json") for item in result.sources]
    )


def typed_result_reference_sha256(reference: TypedResultReferenceV1) -> str:
    return canonical_json_sha256(reference.model_dump(mode="json"))


def build_typed_result_reference(
    *,
    context: ResultReferenceAuthorizationContextV1,
    receipt: PersistentStepReceipt,
    selector: ResultSelectorV1,
    expected_kind: ScalarKind,
    expected_unit: str,
    nullable: bool = False,
    failure_semantics: Literal[
        "required", "optional", "clarify_on_null", "block_on_null"
    ] = "required",
) -> TypedResultReferenceV1:
    """Build a server-owned reference only after verifying its Receipt and scope."""

    if not context.authorized:
        raise ResultReferenceResolutionError("reference_not_authorized")
    if context.revision_state != "ready":
        raise ResultReferenceResolutionError("reference_revision_unavailable")
    if receipt.status != "succeeded" or receipt.output is None or receipt.output_sha256 is None:
        raise ResultReferenceResolutionError("reference_receipt_not_succeeded")
    if canonical_json_sha256(receipt.output) != receipt.output_sha256:
        raise ResultReferenceResolutionError("reference_receipt_integrity_invalid")
    try:
        result = DatasetToolResult.model_validate_json(
            json.dumps(receipt.output, ensure_ascii=False, sort_keys=True)
        )
    except ValidationError:
        raise ResultReferenceResolutionError("reference_tool_result_invalid") from None
    if (
        receipt.execution_id != context.execution_id
        or result.project_id != context.project_id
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
        raise ResultReferenceResolutionError("reference_tool_result_scope_mismatch")
    return TypedResultReferenceV1(
        execution_id=context.execution_id,
        project_id=context.project_id,
        binding=context.binding,
        normalized_sha256=context.normalized_sha256,
        authorization_version=context.authorization_version,
        producer_step_id=receipt.step_id,
        receipt_output_sha256=receipt.output_sha256,
        selector=selector,
        expected_kind=expected_kind,
        expected_unit=expected_unit,
        source_manifest_sha256=dataset_source_manifest_sha256(result),
        nullable=nullable,
        failure_semantics=failure_semantics,
    )


def _unavailable_action(reference: TypedResultReferenceV1, state: str) -> str:
    if state == "failed":
        return "block"
    if reference.failure_semantics == "optional":
        return "omit"
    if reference.failure_semantics == "clarify_on_null":
        return "clarify"
    return "block"


def _validate_scalar_format(result: DatasetResultValue) -> None:
    value = result.value
    if result.kind == "null":
        return
    if value is None:
        raise ResultReferenceResolutionError("reference_value_format_invalid")
    if result.kind == "decimal":
        if not DECIMAL_RE.fullmatch(value):
            raise ResultReferenceResolutionError("reference_value_format_invalid")
        try:
            parsed = Decimal(value)
        except InvalidOperation:
            raise ResultReferenceResolutionError("reference_value_format_invalid") from None
        if not parsed.is_finite():
            raise ResultReferenceResolutionError("reference_value_format_invalid")
    elif result.kind == "integer" and not INTEGER_RE.fullmatch(value):
        raise ResultReferenceResolutionError("reference_value_format_invalid")
    elif result.kind == "boolean" and value not in {"true", "false"}:
        raise ResultReferenceResolutionError("reference_value_format_invalid")
    elif result.kind == "date":
        try:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError:
            raise ResultReferenceResolutionError("reference_value_format_invalid") from None


class TypedResultReferenceResolver:
    """Resolve a reference without mutating state or invoking a Tool."""

    def resolve(
        self,
        reference: TypedResultReferenceV1,
        *,
        context: ResultReferenceAuthorizationContextV1,
        receipt: PersistentStepReceipt,
    ) -> TypedResultResolutionV1:
        reference_hash = typed_result_reference_sha256(reference)
        self._validate_scope(reference, context, receipt)

        if receipt.status != "succeeded":
            return TypedResultResolutionV1(
                reference_sha256=reference_hash,
                execution_id=reference.execution_id,
                producer_step_id=reference.producer_step_id,
                receipt_output_sha256=reference.receipt_output_sha256,
                source_manifest_sha256=None,
                receipt_verified=False,
                source_verified=False,
                value_state="failed",
                action="block",
            )
        if receipt.output is None or receipt.output_sha256 is None:
            raise ResultReferenceResolutionError("reference_receipt_integrity_invalid")
        if canonical_json_sha256(receipt.output) != receipt.output_sha256:
            raise ResultReferenceResolutionError("reference_receipt_integrity_invalid")
        if receipt.output_sha256 != reference.receipt_output_sha256:
            raise ResultReferenceResolutionError("reference_receipt_hash_mismatch")

        try:
            result = DatasetToolResult.model_validate_json(
                json.dumps(receipt.output, ensure_ascii=False, sort_keys=True)
            )
        except ValidationError:
            raise ResultReferenceResolutionError("reference_tool_result_invalid") from None
        self._validate_result_scope(reference, context, result)

        source_hash = dataset_source_manifest_sha256(result)
        if source_hash != reference.source_manifest_sha256:
            raise ResultReferenceResolutionError("reference_source_manifest_mismatch")

        selector = reference.selector
        if selector.row_index >= len(result.rows):
            return self._unavailable(reference, reference_hash, "missing")
        row = result.rows[selector.row_index]
        cells = row.dimensions if selector.section == "dimensions" else row.measures
        cell = next((item for item in cells if item.key == selector.key), None)
        if cell is None:
            return self._unavailable(reference, reference_hash, "missing")

        scalar = cell.result
        _validate_scalar_format(scalar)
        actual_unit = scalar.unit or "unitless"
        if scalar.kind == "null":
            if actual_unit != reference.expected_unit:
                raise ResultReferenceResolutionError("reference_unit_mismatch")
            if reference.nullable:
                action = (
                    "omit"
                    if reference.failure_semantics == "optional"
                    else "clarify"
                    if reference.failure_semantics == "clarify_on_null"
                    else "block"
                    if reference.failure_semantics == "block_on_null"
                    else "materialize_null"
                )
            else:
                action = _unavailable_action(reference, "null")
            return TypedResultResolutionV1(
                reference_sha256=reference_hash,
                execution_id=reference.execution_id,
                producer_step_id=reference.producer_step_id,
                receipt_output_sha256=reference.receipt_output_sha256,
                source_manifest_sha256=source_hash,
                receipt_verified=True,
                source_verified=True,
                value_state="null",
                action=action,
                kind=reference.expected_kind,
                unit=actual_unit,
            )

        if scalar.kind != reference.expected_kind:
            raise ResultReferenceResolutionError("reference_type_mismatch")
        if actual_unit != reference.expected_unit:
            raise ResultReferenceResolutionError("reference_unit_mismatch")
        return TypedResultResolutionV1(
            reference_sha256=reference_hash,
            execution_id=reference.execution_id,
            producer_step_id=reference.producer_step_id,
            receipt_output_sha256=reference.receipt_output_sha256,
            source_manifest_sha256=source_hash,
            receipt_verified=True,
            source_verified=True,
            value_state="value",
            action="materialize",
            kind=reference.expected_kind,
            value=scalar.value,
            unit=actual_unit,
        )

    @staticmethod
    def _validate_scope(reference, context, receipt) -> None:
        if (
            reference.execution_id != context.execution_id
            or reference.project_id != context.project_id
            or reference.binding != context.binding
            or reference.normalized_sha256 != context.normalized_sha256
        ):
            raise ResultReferenceResolutionError("reference_scope_mismatch")
        if receipt.execution_id != reference.execution_id:
            raise ResultReferenceResolutionError("reference_receipt_execution_mismatch")
        if receipt.step_id != reference.producer_step_id:
            raise ResultReferenceResolutionError("reference_receipt_step_mismatch")
        if not context.authorized:
            raise ResultReferenceResolutionError("reference_not_authorized")
        if context.revision_state != "ready":
            raise ResultReferenceResolutionError("reference_revision_unavailable")
        if reference.authorization_version != context.authorization_version:
            raise ResultReferenceResolutionError("reference_authorization_stale")

    @staticmethod
    def _validate_result_scope(reference, context, result) -> None:
        if (
            result.project_id != context.project_id
            or result.project_id != reference.project_id
            or result.asset_id != context.binding.asset_id
            or result.asset_revision_id != context.binding.asset_revision_id
            or result.dataset_revision_id != context.binding.dataset_revision_id
        ):
            raise ResultReferenceResolutionError("reference_tool_result_scope_mismatch")
        if any(
            source.project_id != context.project_id
            or source.asset_id != context.binding.asset_id
            or source.asset_revision_id != context.binding.asset_revision_id
            or source.dataset_revision_id != context.binding.dataset_revision_id
            or source.normalized_sha256 != context.normalized_sha256
            for source in result.sources
        ):
            raise ResultReferenceResolutionError("reference_source_scope_mismatch")

    @staticmethod
    def _unavailable(reference, reference_hash, state):
        return TypedResultResolutionV1(
            reference_sha256=reference_hash,
            execution_id=reference.execution_id,
            producer_step_id=reference.producer_step_id,
            receipt_output_sha256=reference.receipt_output_sha256,
            source_manifest_sha256=reference.source_manifest_sha256,
            receipt_verified=True,
            source_verified=True,
            value_state=state,
            action=_unavailable_action(reference, state),
        )


__all__ = [
    "TypedResultReferenceResolver",
    "build_typed_result_reference",
    "dataset_source_manifest_sha256",
    "typed_result_reference_sha256",
]
