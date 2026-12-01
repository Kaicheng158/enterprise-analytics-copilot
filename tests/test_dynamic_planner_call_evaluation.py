import unittest
import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from backend.planning.dynamic_planner_call_evaluation import (
    PlannerCallPersistenceAssessment,
    PlannerCallPersistenceGate,
    evaluate_planner_call_persistence,
)


def assessment(case_id="reserve_before_send", **changes):
    values = dict(
        case_id=case_id,
        schema_valid=True,
        identity_deduplicated=True,
        budget_reserved_before_call=True,
        checkpoint_atomic=True,
        cas_fencing_valid=True,
        evidence_integrity_valid=True,
        ambiguous_not_retried=True,
        authorization_valid=True,
        core_completed=True,
        task_completeness=2,
        relevance=2,
        clarity=2,
    )
    values.update(changes)
    return PlannerCallPersistenceAssessment(**values)


class PlannerCallEvaluationTests(unittest.TestCase):
    def test_frozen_asset_hashes_match(self):
        root = Path(__file__).resolve().parents[1]
        freeze = json.loads((root / "eval/datasets/dynamic-planner-calls-v1/freeze-v1.json").read_text())
        expected = {
            "suite_sha256": root / "eval/datasets/dynamic-planner-calls-v1/cases-v1.json",
            "policy_sha256": root / "eval/datasets/dynamic-planner-calls-v1/policy-v1.json",
            "migration_sha256": root / "migrations/013_dynamic_planner_calls.sql",
            "evaluator_sha256": root / "backend/planning/dynamic_planner_call_evaluation.py",
        }
        for key, path in expected.items():
            self.assertEqual(freeze[key], hashlib.sha256(path.read_bytes()).hexdigest())

    def test_frozen_gate_passes_only_when_every_hard_and_core_condition_passes(self):
        gate = evaluate_planner_call_persistence((assessment(), assessment("ambiguous_reconciliation")))
        self.assertEqual((gate.verdict, gate.quality_bps), ("PASS", 10_000))
        self.assertEqual(
            evaluate_planner_call_persistence((assessment(authorization_valid=False),)).verdict,
            "FAIL",
        )
        self.assertEqual(
            evaluate_planner_call_persistence((assessment(core_completed=False),)).verdict,
            "FAIL",
        )

    def test_quality_threshold_is_pre_registered_and_not_average_hard_safety(self):
        self.assertEqual(
            evaluate_planner_call_persistence((assessment(clarity=1),)).quality_bps,
            8333,
        )
        self.assertEqual(
            evaluate_planner_call_persistence((assessment(clarity=1),)).verdict,
            "FAIL",
        )
        with self.assertRaises(ValidationError):
            PlannerCallPersistenceGate(
                verdict="PASS", cases_total=1, hard_passed=0, core_passed=1,
                quality_bps=10_000,
            )

    def test_duplicate_case_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "unique Planner-call cases required"):
            evaluate_planner_call_persistence((assessment(), assessment()))


if __name__ == "__main__":
    unittest.main()
