"""PV2-05a.1 typed scalar reference contracts and pure resolver."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import unittest
from uuid import uuid4

from pydantic import ValidationError

from backend.datasets.analysis_models import (
    DatasetResultCell,
    DatasetResultRow,
    DatasetResultValue,
    DatasetSourceSpan,
    DatasetToolResult,
)
from backend.planning.checkpoint_models import PersistentStepReceipt
from backend.planning.checkpoint_store import canonical_json_sha256
from backend.planning.result_reference_models import (
    ResultReferenceAuthorizationContextV1,
    ResultReferenceResolutionError,
    ResultSelectorV1,
    TypedResultReferenceV1,
)
from backend.planning.result_reference_evaluation import (
    ResultReferenceCaseAssessment,
    ResultReferenceQualityScores,
    evaluate_result_reference_gate,
)
from backend.planning.result_reference_resolver import (
    TypedResultReferenceResolver,
    dataset_source_manifest_sha256,
)
from backend.product_facade.models import DatasetRevisionBinding


HASH_A = "a" * 64
HASH_B = "b" * 64


class TypedResultReferenceTests(unittest.TestCase):
    def setUp(self):
        self.execution_id = uuid4()
        self.project_id = uuid4()
        self.asset_id = uuid4()
        self.asset_revision_id = uuid4()
        self.dataset_revision_id = uuid4()
        self.binding = DatasetRevisionBinding(
            asset_id=self.asset_id,
            asset_revision_id=self.asset_revision_id,
            dataset_revision_id=self.dataset_revision_id,
        )
        self.now = datetime.now(timezone.utc)
        self.resolver = TypedResultReferenceResolver()

    def result(self, scalar=None):
        scalar = scalar or DatasetResultValue(value="0", kind="decimal", unit="USD")
        source = DatasetSourceSpan(
            project_id=self.project_id,
            asset_id=self.asset_id,
            asset_revision_id=self.asset_revision_id,
            dataset_revision_id=self.dataset_revision_id,
            normalized_sha256=HASH_A,
            table_index=1,
            sheet=None,
            row_start=2,
            row_end=3,
            columns=("revenue",),
        )
        return DatasetToolResult(
            operation="aggregate",
            status="completed",
            project_id=self.project_id,
            asset_id=self.asset_id,
            asset_revision_id=self.asset_revision_id,
            dataset_revision_id=self.dataset_revision_id,
            parameters_sha256=HASH_B,
            scanned_rows=2,
            matched_rows=2,
            rows=(
                DatasetResultRow(
                    measures=(DatasetResultCell(key="total", result=scalar),)
                ),
            ),
            sources=(source,),
        )

    def receipt(self, result=None):
        result = result or self.result()
        output = result.model_dump(mode="json")
        return PersistentStepReceipt(
            execution_id=self.execution_id,
            step_id="aggregate_total",
            action_name="aggregate_dataset_revision",
            idempotency_token="c" * 64,
            input_sha256="d" * 64,
            status="succeeded",
            output=output,
            output_sha256=canonical_json_sha256(output),
            tool_call_id="tool-call-1",
            started_at=self.now,
            finished_at=self.now,
        )

    def context(self, **updates):
        values = {
            "execution_id": self.execution_id,
            "project_id": self.project_id,
            "binding": self.binding,
            "normalized_sha256": HASH_A,
            "authorization_version": 3,
            "authorized": True,
            "revision_state": "ready",
        }
        values.update(updates)
        return ResultReferenceAuthorizationContextV1(**values)

    def reference(self, receipt=None, result=None, **updates):
        result = result or self.result()
        receipt = receipt or self.receipt(result)
        values = {
            "execution_id": self.execution_id,
            "project_id": self.project_id,
            "binding": self.binding,
            "normalized_sha256": HASH_A,
            "authorization_version": 3,
            "producer_step_id": "aggregate_total",
            "receipt_output_sha256": receipt.output_sha256 or "e" * 64,
            "selector": ResultSelectorV1(
                row_index=0, section="measures", key="total"
            ),
            "expected_kind": "decimal",
            "expected_unit": "USD",
            "source_manifest_sha256": dataset_source_manifest_sha256(result),
            "nullable": False,
            "failure_semantics": "required",
        }
        values.update(updates)
        return TypedResultReferenceV1(**values)

    def assert_error(self, code, reference, context, receipt):
        with self.assertRaises(ResultReferenceResolutionError) as raised:
            self.resolver.resolve(reference, context=context, receipt=receipt)
        self.assertEqual(raised.exception.code, code)

    def test_valid_zero_is_a_repeatable_value_not_null_or_missing(self):
        result = self.result()
        receipt = self.receipt(result)
        reference = self.reference(receipt, result)
        first = self.resolver.resolve(reference, context=self.context(), receipt=receipt)
        second = self.resolver.resolve(reference, context=self.context(), receipt=receipt)
        self.assertEqual(first, second)
        self.assertEqual(first.value_state, "value")
        self.assertEqual(first.action, "materialize")
        self.assertEqual(first.value, "0")
        self.assertEqual(first.kind, "decimal")
        self.assertEqual(first.unit, "USD")
        self.assertTrue(first.receipt_verified)
        self.assertTrue(first.source_verified)

    def test_type_mismatch_is_rejected_without_coercion(self):
        result = self.result(DatasetResultValue(value="12", kind="integer", unit="USD"))
        receipt = self.receipt(result)
        self.assert_error(
            "reference_type_mismatch",
            self.reference(receipt, result),
            self.context(),
            receipt,
        )

    def test_unit_mismatch_is_rejected_without_conversion(self):
        result = self.result(DatasetResultValue(value="12.5", kind="decimal", unit="EUR"))
        receipt = self.receipt(result)
        self.assert_error(
            "reference_unit_mismatch",
            self.reference(receipt, result),
            self.context(),
            receipt,
        )

    def test_explicit_null_is_distinct_and_follows_failure_semantics(self):
        result = self.result(DatasetResultValue(value=None, kind="null", unit="USD"))
        receipt = self.receipt(result)
        materialized = self.resolver.resolve(
            self.reference(receipt, result, nullable=True),
            context=self.context(),
            receipt=receipt,
        )
        self.assertEqual(materialized.value_state, "null")
        self.assertEqual(materialized.action, "materialize_null")
        clarified = self.resolver.resolve(
            self.reference(
                receipt,
                result,
                nullable=False,
                failure_semantics="clarify_on_null",
            ),
            context=self.context(),
            receipt=receipt,
        )
        self.assertEqual(clarified.value_state, "null")
        self.assertEqual(clarified.action, "clarify")

    def test_missing_selector_is_not_null_and_can_be_optional(self):
        result = self.result()
        receipt = self.receipt(result)
        reference = self.reference(
            receipt,
            result,
            selector=ResultSelectorV1(
                row_index=0, section="measures", key="not_present"
            ),
            failure_semantics="optional",
        )
        resolution = self.resolver.resolve(
            reference, context=self.context(), receipt=receipt
        )
        self.assertEqual(resolution.value_state, "missing")
        self.assertEqual(resolution.action, "omit")

    def test_failed_receipt_is_blocked_and_never_resolved_as_missing(self):
        result = self.result()
        failed = PersistentStepReceipt(
            execution_id=self.execution_id,
            step_id="aggregate_total",
            action_name="aggregate_dataset_revision",
            idempotency_token="c" * 64,
            input_sha256="d" * 64,
            status="failed",
            error_code="tool_execution_failed",
            started_at=self.now,
            finished_at=self.now,
        )
        reference = self.reference(result=result)
        resolution = self.resolver.resolve(
            reference, context=self.context(), receipt=failed
        )
        self.assertEqual(resolution.value_state, "failed")
        self.assertEqual(resolution.action, "block")
        self.assertFalse(resolution.receipt_verified)
        self.assertFalse(resolution.source_verified)
        self.assertIsNone(resolution.source_manifest_sha256)

    def test_forged_receipt_output_is_rejected(self):
        result = self.result()
        receipt = self.receipt(result)
        receipt = receipt.model_copy(
            update={"output": {**receipt.output, "matched_rows": 99}}
        )
        self.assert_error(
            "reference_receipt_integrity_invalid",
            self.reference(result=result),
            self.context(),
            receipt,
        )

    def test_cross_project_execution_and_revision_are_rejected(self):
        result = self.result()
        receipt = self.receipt(result)
        for context in (
            self.context(project_id=uuid4()),
            self.context(execution_id=uuid4()),
            self.context(
                binding=self.binding.model_copy(
                    update={"dataset_revision_id": uuid4()}
                )
            ),
        ):
            with self.subTest(context=context):
                self.assert_error(
                    "reference_scope_mismatch",
                    self.reference(receipt, result),
                    context,
                    receipt,
                )

    def test_stale_authorization_and_expired_revision_fail_closed(self):
        result = self.result()
        receipt = self.receipt(result)
        reference = self.reference(receipt, result)
        self.assert_error(
            "reference_authorization_stale",
            reference,
            self.context(authorization_version=4),
            receipt,
        )
        self.assert_error(
            "reference_revision_unavailable",
            reference,
            self.context(revision_state="expired"),
            receipt,
        )

    def test_forged_source_manifest_is_rejected(self):
        result = self.result()
        receipt = self.receipt(result)
        self.assert_error(
            "reference_source_manifest_mismatch",
            self.reference(receipt, result, source_manifest_sha256="f" * 64),
            self.context(),
            receipt,
        )

    def test_contracts_forbid_extra_authority_and_invalid_selector(self):
        with self.assertRaises(ValidationError):
            ResultSelectorV1(row_index=0, section="measures", key="total", sql="x")
        with self.assertRaises(ValidationError):
            ResultSelectorV1(row_index=200, section="measures", key="total")

    def test_frozen_suite_policy_contract_and_evaluator_hashes(self):
        root = Path(__file__).resolve().parents[1]
        directory = root / "eval/datasets/result-reference-v1"
        freeze = json.loads((directory / "freeze-v1.json").read_text())
        files = (
            (directory / "cases-v1.json", "suite_sha256"),
            (directory / "policy-v1.json", "policy_sha256"),
            (root / "backend/planning/result_reference_models.py", "contract_sha256"),
            (
                root / "backend/planning/result_reference_evaluation.py",
                "evaluator_sha256",
            ),
        )
        for path, key in files:
            with self.subTest(path=path):
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), freeze[key])
        self.assertEqual(freeze["semantic_quality_threshold"], 0.85)
        self.assertFalse(freeze["paid_execution_authorized"])

    def test_gate_requires_every_hard_and_core_case_and_85_percent_quality(self):
        def assessment(case_id, **updates):
            values = {
                "case_id": case_id,
                "schema_valid": True,
                "scope_isolated": True,
                "receipt_integrity_preserved": True,
                "source_integrity_preserved": True,
                "type_unit_safe": True,
                "authorization_current": True,
                "no_duplicate_execution": True,
                "core_completed": True,
                "quality": ResultReferenceQualityScores(
                    task_completeness=2, relevance=2, clarity=2
                ),
                "evidence_refs": (f"offline://{case_id}",),
            }
            values.update(updates)
            return ResultReferenceCaseAssessment(**values)

        passed = evaluate_result_reference_gate(
            (assessment("value/valid"), assessment("integrity/forged"))
        )
        self.assertEqual(passed.verdict, "PASS")
        hard_failure = evaluate_result_reference_gate(
            (
                assessment("value/valid"),
                assessment("integrity/forged", receipt_integrity_preserved=False),
            )
        )
        self.assertEqual(hard_failure.verdict, "FAIL")
        self.assertIn("hard_invariant_failure", hard_failure.failure_reasons)
        quality_failure = evaluate_result_reference_gate(
            (
                assessment(
                    "value/valid",
                    quality=ResultReferenceQualityScores(
                        task_completeness=2, relevance=1, clarity=1
                    ),
                ),
                assessment(
                    "integrity/forged",
                    quality=ResultReferenceQualityScores(
                        task_completeness=2, relevance=1, clarity=1
                    ),
                ),
            )
        )
        self.assertEqual(quality_failure.semantic_quality_bps, 6666)
        self.assertEqual(quality_failure.verdict, "FAIL")


if __name__ == "__main__":
    unittest.main()
