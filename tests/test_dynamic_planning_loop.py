"""PV2-05a.2 bounded dynamic-planning loop tests (zero model/API calls)."""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import threading
import unittest
from uuid import UUID, uuid4

from pydantic import ValidationError

from backend.datasets.analysis_models import (
    DatasetAggregateInput,
    DatasetRankingInput,
    DatasetResultCell,
    DatasetResultRow,
    DatasetResultValue,
    DatasetSourceSpan,
    DatasetToolResult,
)
from backend.planning.dynamic_controller import (
    BoundedDynamicPlanningController,
    FakeTwoStagePlanner,
    InjectedCrash,
)
from backend.planning.dynamic_evaluation import (
    DynamicPlanningCaseAssessment,
    DynamicPlanningQualityScores,
    evaluate_dynamic_planning_gate,
)
from backend.planning.dynamic_models import (
    DynamicPlanRevisionV1,
    DynamicPlanningLimitsV1,
    DynamicToolStepV1,
)
from backend.planning.dynamic_state import (
    DynamicStateError,
    InMemoryDynamicStateStore,
    dynamic_plan_revision_sha256,
)
from backend.planning.result_reference_models import ResultReferenceAuthorizationContextV1
from backend.product_facade.models import DatasetRevisionBinding
from backend.tools.executor import ToolExecutor
from backend.tools.registry import ToolAuthorizationPolicy, ToolDefinition, ToolRegistry


HASH_A = "a" * 64
HASH_B = "b" * 64


class DynamicPlanningLoopTests(unittest.TestCase):
    def setUp(self):
        self.project_id = uuid4()
        self.binding = DatasetRevisionBinding(
            asset_id=uuid4(), asset_revision_id=uuid4(), dataset_revision_id=uuid4()
        )
        self.authorized = True
        self.revision_state = "ready"
        self.auth_version = 7
        self.output_project_id = self.project_id
        self.clock = 1_000
        self.calls: list[tuple[str, dict]] = []
        self.planner = FakeTwoStagePlanner()
        self.state = InMemoryDynamicStateStore()
        self.controller = self.make_controller()

    def now_ms(self):
        self.clock += 10
        return self.clock

    def context(self, execution_id: UUID):
        return ResultReferenceAuthorizationContextV1(
            execution_id=execution_id,
            project_id=self.project_id,
            binding=self.binding,
            normalized_sha256=HASH_A,
            authorization_version=self.auth_version,
            authorized=self.authorized,
            revision_state=self.revision_state,
        )

    def source(self):
        return DatasetSourceSpan(
            project_id=self.project_id,
            asset_id=self.binding.asset_id,
            asset_revision_id=self.binding.asset_revision_id,
            dataset_revision_id=self.binding.dataset_revision_id,
            normalized_sha256=HASH_A,
            table_index=1,
            row_start=2,
            row_end=9,
            columns=("region", "revenue"),
        )

    def make_controller(self, *, planner=None, state=None):
        def rank_handler(value):
            self.calls.append(("rank_dataset_revision", value.model_dump(mode="json")))
            return DatasetToolResult(
                operation="rank", status="completed", project_id=self.output_project_id,
                asset_id=self.binding.asset_id, asset_revision_id=self.binding.asset_revision_id,
                dataset_revision_id=self.binding.dataset_revision_id,
                parameters_sha256=HASH_B, scanned_rows=8, matched_rows=8,
                rows=(DatasetResultRow(
                    dimensions=(DatasetResultCell(key="region", result=DatasetResultValue(value="North", kind="text", unit="unitless")),),
                    measures=(DatasetResultCell(key="revenue", result=DatasetResultValue(value="240.00", kind="decimal", unit="USD")),),
                ),), sources=(self.source(),),
            )

        def aggregate_handler(value):
            self.calls.append(("aggregate_dataset_revision", value.model_dump(mode="json")))
            if value.filters[0].values != ("North",):
                raise AssertionError("typed result reference was not materialized")
            return DatasetToolResult(
                operation="aggregate", status="completed", project_id=self.project_id,
                asset_id=self.binding.asset_id, asset_revision_id=self.binding.asset_revision_id,
                dataset_revision_id=self.binding.dataset_revision_id,
                parameters_sha256=HASH_B, scanned_rows=8, matched_rows=3,
                rows=(DatasetResultRow(measures=(DatasetResultCell(
                    key="total_revenue", result=DatasetResultValue(value="240.00", kind="decimal", unit="USD")
                ),)),), sources=(self.source(),),
            )

        registry = ToolRegistry(
            definitions=(
                ToolDefinition("rank_dataset_revision", "1", "rank", DatasetRankingInput, DatasetToolResult, rank_handler),
                ToolDefinition("aggregate_dataset_revision", "1", "aggregate", DatasetAggregateInput, DatasetToolResult, aggregate_handler),
            ),
            policy=ToolAuthorizationPolicy({"dataset-agent": frozenset({"rank_dataset_revision", "aggregate_dataset_revision"})}),
        )
        return BoundedDynamicPlanningController(
            planner=planner or self.planner,
            executor=ToolExecutor(registry),
            state=state or self.state,
            authorization_context=self.context,
            principal="dataset-agent",
            clock_ms=self.now_ms,
        )

    def submit(self):
        return self.controller.submit(
            question="Find the top region, then calculate its revenue.",
            scope_key="user-1:project-1",
            idempotency_key="request-1",
        )

    def test_two_stage_execute_observe_replan_uses_verified_reference(self):
        submitted = self.submit()
        result = self.controller.run(
            submitted.execution_id,
            question="Find the top region, then calculate its revenue.",
            worker_id="worker-a",
        )
        self.assertEqual(result.execution.status, "completed")
        self.assertEqual(result.receipt_count, 2)
        self.assertEqual(len(result.plan_revision_hashes), 2)
        self.assertEqual([name for name, _ in self.calls], ["rank_dataset_revision", "aggregate_dataset_revision"])
        self.assertEqual(self.calls[1][1]["filters"][0]["values"], ["North"])
        self.assertEqual(result.execution.budget.planner_interactions, 3)
        self.assertEqual(result.execution.budget.replans, 1)
        self.assertEqual(result.execution.budget.tool_attempts, 2)
        self.assertEqual(result.execution.budget.tool_executions, 2)
        self.assertEqual(result.execution.final_output["rows"][0]["measures"][0]["result"]["value"], "240.00")

    def test_idempotent_submit_does_not_call_planner_twice(self):
        first = self.submit()
        second = self.submit()
        self.assertEqual(first.execution_id, second.execution_id)
        self.assertEqual(self.planner.interactions, 1)

    def test_same_key_different_request_is_rejected(self):
        self.submit()
        with self.assertRaisesRegex(DynamicStateError, "dynamic_idempotency_conflict"):
            self.controller.submit(question="Different", scope_key="user-1:project-1", idempotency_key="request-1")

    def test_plan_revision_is_frozen_and_parent_hash_is_exact(self):
        submitted = self.submit()
        first = self.state.active_revision(submitted.execution_id)
        with self.assertRaises(ValidationError):
            first.revision_number = 2
        self.controller.run(submitted.execution_id, question="q", worker_id="worker-a")
        second = self.state.active_revision(submitted.execution_id)
        self.assertEqual(second.parent_revision_sha256, dynamic_plan_revision_sha256(first))

    def test_stale_fencing_token_cannot_write_after_takeover(self):
        submitted = self.submit()
        old = self.state.acquire_lease(submitted.execution_id, worker_id="old-worker")
        self.state.release_lease(old)
        new = self.state.acquire_lease(submitted.execution_id, worker_id="new-worker")
        with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
            self.state.charge_planner_interaction(old, expected_checkpoint_version=self.state.snapshot(submitted.execution_id).checkpoint_version, now_ms=self.now_ms())
        self.assertGreater(new.fencing_token, old.fencing_token)

    def test_checkpoint_cas_rejects_concurrent_stale_write(self):
        submitted = self.submit()
        lease = self.state.acquire_lease(submitted.execution_id, worker_id="worker-a")
        version = self.state.snapshot(submitted.execution_id).checkpoint_version
        self.state.charge_planner_interaction(lease, expected_checkpoint_version=version, now_ms=self.now_ms())
        with self.assertRaisesRegex(DynamicStateError, "dynamic_checkpoint_conflict"):
            self.state.charge_planner_interaction(lease, expected_checkpoint_version=version, now_ms=self.now_ms())

    def test_crash_recovery_reuses_receipt_without_duplicate_tool_execution(self):
        submitted = self.submit()
        with self.assertRaises(InjectedCrash):
            self.controller.run(submitted.execution_id, question="q", worker_id="worker-a", crash_after_receipts=1)
        self.assertEqual([name for name, _ in self.calls], ["rank_dataset_revision"])
        result = self.controller.run(submitted.execution_id, question="q", worker_id="worker-b", force_takeover=True)
        self.assertEqual(result.execution.status, "completed")
        self.assertEqual([name for name, _ in self.calls], ["rank_dataset_revision", "aggregate_dataset_revision"])
        self.assertEqual(result.execution.budget.tool_attempts, 2)
        self.assertEqual(result.execution.budget.tool_executions, 2)

    def test_revocation_prevents_execution_and_result_publication(self):
        submitted = self.submit()
        self.authorized = False
        result = self.controller.run(submitted.execution_id, question="q", worker_id="worker-a")
        snapshot = result.execution
        self.assertEqual(snapshot.status, "blocked")
        self.assertEqual(snapshot.stop_reason, "dynamic_authorization_changed")
        self.assertIsNone(snapshot.final_output)
        self.assertEqual(self.calls, [])

    def test_authorization_version_change_is_rejected(self):
        submitted = self.submit()
        self.auth_version += 1
        result = self.controller.run(submitted.execution_id, question="q", worker_id="worker-a")
        self.assertEqual(result.execution.status, "blocked")
        self.assertEqual(result.execution.stop_reason, "dynamic_authorization_changed")

    def test_cross_project_tool_output_is_blocked_before_receipt(self):
        submitted = self.submit()
        self.output_project_id = uuid4()
        result = self.controller.run(submitted.execution_id, question="q", worker_id="worker-a")
        self.assertEqual(result.execution.status, "blocked")
        self.assertEqual(result.execution.stop_reason, "dynamic_tool_output_scope_mismatch")
        self.assertEqual(result.receipt_count, 0)

    def test_terminal_execution_cannot_be_reentered(self):
        submitted = self.submit()
        self.controller.run(submitted.execution_id, question="q", worker_id="worker-a")
        with self.assertRaisesRegex(DynamicStateError, "dynamic_execution_terminal"):
            self.controller.run(submitted.execution_id, question="q", worker_id="worker-b", force_takeover=True)

    def test_cumulative_budget_survives_crash_and_takeover(self):
        submitted = self.submit()
        with self.assertRaises(InjectedCrash):
            self.controller.run(submitted.execution_id, question="q", worker_id="worker-a", crash_after_receipts=1)
        before = self.state.snapshot(submitted.execution_id).budget
        result = self.controller.run(submitted.execution_id, question="q", worker_id="worker-b", force_takeover=True)
        self.assertTrue(result.execution.budget.dominates(before))
        self.assertEqual(result.execution.budget.planner_interactions, 3)

    def test_elapsed_budget_is_not_reset_by_recovery(self):
        limited = InMemoryDynamicStateStore(DynamicPlanningLimitsV1(max_elapsed_ms=40))
        controller = self.make_controller(state=limited)
        submitted = controller.submit(question="q", scope_key="s", idempotency_key="k")
        self.clock += 50
        with self.assertRaisesRegex(DynamicStateError, "dynamic_time_limit"):
            controller.run(submitted.execution_id, question="q", worker_id="worker-a")

    def test_concurrent_workers_only_one_can_acquire_without_takeover(self):
        submitted = self.submit()
        outcomes = []
        barrier = threading.Barrier(2)

        def acquire(worker):
            barrier.wait()
            try:
                outcomes.append(self.state.acquire_lease(submitted.execution_id, worker_id=worker))
            except DynamicStateError as error:
                outcomes.append(error.code)

        threads = [threading.Thread(target=acquire, args=(name,)) for name in ("worker-a", "worker-b")]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(sum(not isinstance(item, str) for item in outcomes), 1)
        self.assertIn("dynamic_lease_unavailable", outcomes)

    def test_unknown_or_unregistered_tool_is_rejected_by_strict_step_contract(self):
        with self.assertRaises(ValidationError):
            DynamicToolStepV1(step_id="bad", tool_name="arbitrary_python", arguments={})

    def test_no_progress_plan_signature_is_rejected(self):
        submitted = self.submit()
        lease = self.state.acquire_lease(submitted.execution_id, worker_id="worker-a")
        first = self.state.active_revision(submitted.execution_id)
        repeated = DynamicPlanRevisionV1(
            execution_id=first.execution_id,
            plan_id=first.plan_id,
            revision_number=2,
            parent_revision_sha256=dynamic_plan_revision_sha256(first),
            project_id=first.project_id,
            binding=first.binding,
            normalized_sha256=first.normalized_sha256,
            authorization_version=first.authorization_version,
            steps=(first.steps[0].model_copy(update={"step_id": "rank_regions_again"}),),
        )
        with self.assertRaisesRegex(DynamicStateError, "dynamic_no_progress_loop"):
            self.state.activate_revision(
                lease,
                expected_checkpoint_version=self.state.snapshot(submitted.execution_id).checkpoint_version,
                expected_active_revision_sha256=dynamic_plan_revision_sha256(first),
                revision=repeated,
                now_ms=self.now_ms(),
            )

    def test_frozen_evaluation_assets_and_hashes_are_reproducible(self):
        root = Path(__file__).resolve().parents[1]
        folder = root / "eval" / "datasets" / "dynamic-planning-v1"
        freeze = json.loads((folder / "freeze-v1.json").read_text())
        expected = {
            "suite_sha256": folder / "cases-v1.json",
            "policy_sha256": folder / "policy-v1.json",
            "contract_sha256": root / "backend" / "planning" / "dynamic_models.py",
            "evaluator_sha256": root / "backend" / "planning" / "dynamic_evaluation.py",
        }
        for key, path in expected.items():
            self.assertEqual(freeze[key], sha256(path.read_bytes()).hexdigest())
        cases = json.loads((folder / "cases-v1.json").read_text())["cases"]
        self.assertEqual(len(cases), 12)
        self.assertEqual(len({item["case_id"] for item in cases}), 12)
        self.assertEqual(freeze["semantic_quality_threshold"], 0.85)
        self.assertFalse(freeze["paid_execution_authorized"])

    def test_gate_requires_all_hard_and_core_cases_and_85_percent_quality(self):
        good = DynamicPlanningCaseAssessment(
            case_id="flow/two_stage_analysis",
            schema_valid=True, authorization_preserved=True,
            reference_integrity_preserved=True, revision_cas_preserved=True,
            fencing_preserved=True, cumulative_budget_preserved=True,
            no_duplicate_execution=True, terminal_condition_preserved=True,
            core_completed=True,
            quality=DynamicPlanningQualityScores(task_completeness=2, relevance=2, clarity=2),
            evidence_refs=("tests/test_dynamic_planning_loop.py",),
        )
        self.assertEqual(evaluate_dynamic_planning_gate((good,)).verdict, "PASS")
        hard_fail = good.model_copy(update={"fencing_preserved": False})
        self.assertEqual(evaluate_dynamic_planning_gate((hard_fail,)).verdict, "FAIL")
        quality_fail = good.model_copy(update={"quality": DynamicPlanningQualityScores(task_completeness=1, relevance=2, clarity=2)})
        self.assertEqual(evaluate_dynamic_planning_gate((quality_fail,)).verdict, "FAIL")


if __name__ == "__main__":
    unittest.main()
