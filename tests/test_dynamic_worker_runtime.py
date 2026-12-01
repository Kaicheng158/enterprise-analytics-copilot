"""Offline contract tests for the default-off dynamic Worker Runtime."""

from __future__ import annotations

import os
import unittest

from pydantic import ValidationError

from backend.planning.dynamic_worker_evaluation import (
    DynamicWorkerCaseAssessmentV1,
    evaluate_dynamic_worker_gate,
)
from backend.planning.dynamic_worker_runtime import (
    DynamicWorkerRuntime,
    DynamicWorkerSettingsV1,
    load_dynamic_worker_settings,
)


class DynamicWorkerRuntimeContractTests(unittest.TestCase):
    def test_runtime_is_default_off_and_environment_is_strict(self):
        original = os.environ.pop("DYNAMIC_WORKER_RUNTIME_ENABLED", None)
        self.addCleanup(self._restore, original)
        self.assertFalse(load_dynamic_worker_settings().enabled)
        os.environ["DYNAMIC_WORKER_RUNTIME_ENABLED"] = "yes"
        with self.assertRaisesRegex(ValueError, "invalid DYNAMIC_WORKER_RUNTIME_ENABLED"):
            load_dynamic_worker_settings()

    @staticmethod
    def _restore(value):
        if value is None:
            os.environ.pop("DYNAMIC_WORKER_RUNTIME_ENABLED", None)
        else:
            os.environ["DYNAMIC_WORKER_RUNTIME_ENABLED"] = value

    def test_settings_reject_unknown_fields_and_unsafe_heartbeat(self):
        with self.assertRaises(ValidationError):
            DynamicWorkerSettingsV1(enabled=True, extra_setting=True)
        controller = object()
        store = type("Store", (), {"lease_ttl_seconds": 1})()
        with self.assertRaisesRegex(ValueError, "heartbeat interval"):
            DynamicWorkerRuntime(
                controller=controller,
                store=store,
                settings=DynamicWorkerSettingsV1(
                    enabled=True, heartbeat_interval_ms=1_000
                ),
            )

    def test_frozen_gate_requires_every_hard_and_core_case(self):
        passing = DynamicWorkerCaseAssessmentV1(
            case_id="heartbeat/long_tool",
            schema_valid=True,
            lease_owner_valid=True,
            fencing_valid=True,
            checkpoint_cas_valid=True,
            no_stale_publication=True,
            cumulative_budget_preserved=True,
            authorization_preserved=True,
            recovery_safe=True,
            core_completed=True,
            task_completeness=2,
            relevance=2,
            clarity=2,
            evidence_refs=("tests/db/test_dynamic_worker_runtime.py",),
        )
        self.assertEqual(evaluate_dynamic_worker_gate((passing,)).verdict, "PASS")
        failed = passing.model_copy(update={"no_stale_publication": False})
        self.assertEqual(evaluate_dynamic_worker_gate((failed,)).verdict, "FAIL")


if __name__ == "__main__":
    unittest.main()
