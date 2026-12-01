"""PV2-05a.3 dynamic planning on an isolated PostgreSQL database."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid

import psycopg
from psycopg import sql

from backend.planning.dynamic_controller import FakeTwoStagePlanner, InjectedCrash
from backend.planning.dynamic_models import (
    DynamicPlanningLimitsV1,
    VerifiedDynamicObservationV1,
)
from backend.planning.dynamic_postgres_store import PostgresDynamicStateStore
from backend.planning.dynamic_persistence_evaluation import (
    DynamicPersistenceAssessment,
    evaluate_dynamic_persistence,
)
from backend.planning.dynamic_state import DynamicStateError
from backend.planning.dynamic_state import dynamic_plan_revision_sha256
from scripts.migrate import apply_migrations, connect_kwargs
from tests.test_dynamic_planning_loop import DynamicPlanningLoopTests


class DynamicPlanningPersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = connect_kwargs()
        cls.database_name = "eac_test_dynamic_planning_" + uuid.uuid4().hex
        with psycopg.connect(**cls.admin, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(cls.database_name)))
        cls.addClassCleanup(cls.cleanup_database)
        cls.database = {**cls.admin, "dbname": cls.database_name}
        with psycopg.connect(**cls.database, autocommit=True) as connection:
            apply_migrations(connection)

    @classmethod
    def cleanup_database(cls):
        with psycopg.connect(**cls.admin, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(cls.database_name)))

    @contextmanager
    def connections(self):
        connection = psycopg.connect(**self.database)
        try:
            yield connection
        finally:
            connection.close()

    def setUp(self):
        with psycopg.connect(**self.database, autocommit=True) as connection:
            connection.execute("TRUNCATE agent_runtime.executions CASCADE")
        self.db_now = datetime(2026, 12, 1, 1, 0, tzinfo=UTC)
        self.harness = DynamicPlanningLoopTests(methodName="runTest")
        self.harness.setUp()
        self.store = self.new_store()
        self.planner = FakeTwoStagePlanner()
        self.controller = self.harness.make_controller(planner=self.planner, state=self.store)

    def new_store(self, *, limits=None):
        return PostgresDynamicStateStore(
            self.connections,
            idempotency_secret=b"pv2-05a3-isolated-test-secret-32-bytes-minimum",
            clock=lambda: self.db_now,
            lease_ttl_seconds=5,
            limits=limits,
        )

    def submit(self, controller=None, key="dynamic-persist-001"):
        return (controller or self.controller).submit(
            question="Find the top region, then calculate its revenue.",
            scope_key="synthetic-user:synthetic-project",
            idempotency_key=key,
        )

    def test_migration_reuses_runtime_tables_and_revokes_public_access(self):
        with self.connections() as connection:
            applied = connection.execute("SELECT count(*) FROM app_migrations.applied WHERE name='012_dynamic_planning_runtime.sql'").fetchone()[0]
            tables = connection.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='agent_runtime' AND table_name IN ('dynamic_plan_revisions','dynamic_observations')").fetchone()[0]
            column = connection.execute("SELECT count(*) FROM information_schema.columns WHERE table_schema='agent_runtime' AND table_name='executions' AND column_name='lease_fencing_token'").fetchone()[0]
            privilege = connection.execute("SELECT has_table_privilege('public','agent_runtime.dynamic_plan_revisions','SELECT')").fetchone()[0]
        self.assertEqual((applied, tables, column, privilege), (1, 2, 1, False))

    def test_full_loop_persists_revisions_observations_checkpoints_receipts_and_budget(self):
        submitted = self.submit()
        result = self.controller.run(submitted.execution_id, question="q", worker_id="worker-a")
        self.assertEqual(result.execution.status, "completed")
        self.assertEqual(result.execution.budget.planner_interactions, 3)
        self.assertEqual(result.execution.budget.tool_executions, 2)
        with self.connections() as connection:
            counts = connection.execute("""SELECT
                (SELECT count(*) FROM agent_runtime.dynamic_plan_revisions WHERE execution_id=%s),
                (SELECT count(*) FROM agent_runtime.dynamic_observations WHERE execution_id=%s),
                (SELECT count(*) FROM agent_runtime.checkpoints WHERE execution_id=%s),
                (SELECT count(*) FROM agent_runtime.step_receipts WHERE execution_id=%s)""", (submitted.execution_id,)*4).fetchone()
        self.assertEqual(counts, (2, 2, 10, 2))
        reloaded = self.new_store().snapshot(submitted.execution_id)
        self.assertEqual(reloaded, result.execution)
        self.assertEqual(self.harness.calls[1][1]["filters"][0]["values"], ["North"])

    def test_new_store_recovers_after_crash_without_replaying_succeeded_tool(self):
        submitted = self.submit()
        with self.assertRaises(InjectedCrash):
            self.controller.run(submitted.execution_id, question="q", worker_id="worker-a", crash_after_receipts=1)
        self.assertEqual([item[0] for item in self.harness.calls], ["rank_dataset_revision"])
        before = self.store.snapshot(submitted.execution_id).budget
        self.db_now += timedelta(seconds=6)
        recovered_store = self.new_store()
        recovered = self.harness.make_controller(planner=FakeTwoStagePlanner(), state=recovered_store)
        result = recovered.run(submitted.execution_id, question="q", worker_id="worker-b", force_takeover=True)
        self.assertEqual(result.execution.status, "completed")
        self.assertEqual([item[0] for item in self.harness.calls], ["rank_dataset_revision", "aggregate_dataset_revision"])
        self.assertTrue(result.execution.budget.dominates(before))

    def test_checkpoint_is_readable_by_a_fresh_python_process(self):
        submitted = self.submit(key="subprocess-recovery")
        with self.assertRaises(InjectedCrash):
            self.controller.run(submitted.execution_id, question="q", worker_id="worker-a", crash_after_receipts=1)
        script = """
from contextlib import contextmanager
import json, psycopg
from backend.planning.dynamic_postgres_store import PostgresDynamicStateStore
from scripts.migrate import connect_kwargs
from uuid import UUID
@contextmanager
def connections():
    connection=psycopg.connect(**connect_kwargs())
    try: yield connection
    finally: connection.close()
store=PostgresDynamicStateStore(connections,idempotency_secret=b'pv2-05a3-isolated-test-secret-32-bytes-minimum')
snapshot=store.snapshot(UUID(__import__('os').environ['DYNAMIC_EXECUTION_ID']))
print(json.dumps({'status':snapshot.status,'completed':list(snapshot.completed_step_ids),'tools':snapshot.budget.tool_executions},sort_keys=True))
"""
        environment = dict(os.environ)
        environment["POSTGRES_DB"] = self.database_name
        environment["DYNAMIC_EXECUTION_ID"] = str(submitted.execution_id)
        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=Path(__file__).resolve().parents[2],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        evidence = json.loads(completed.stdout)
        self.assertEqual(evidence, {"completed": ["rank_regions"], "status": "running", "tools": 1})

    def test_expired_takeover_fences_old_worker_and_cas_rejects_stale_version(self):
        submitted = self.submit()
        old = self.store.acquire_lease(submitted.execution_id, worker_id="old-worker")
        version = self.store.snapshot(submitted.execution_id).checkpoint_version
        self.db_now += timedelta(seconds=6)
        new = self.new_store().acquire_lease(submitted.execution_id, worker_id="new-worker")
        self.assertGreater(new.fencing_token, old.fencing_token)
        with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
            self.store.charge_planner_interaction(old, expected_checkpoint_version=version, now_ms=self.harness.now_ms())
        current = self.new_store().snapshot(submitted.execution_id)
        self.new_store().charge_planner_interaction(new, expected_checkpoint_version=current.checkpoint_version, now_ms=self.harness.now_ms())
        with self.assertRaisesRegex(DynamicStateError, "dynamic_checkpoint_conflict"):
            self.new_store().charge_planner_interaction(new, expected_checkpoint_version=current.checkpoint_version, now_ms=self.harness.now_ms())

    def test_idempotency_survives_new_process_and_concurrent_submission(self):
        first = self.submit()
        second_planner = FakeTwoStagePlanner()
        second = self.harness.make_controller(planner=second_planner, state=self.new_store())
        duplicate = self.submit(second)
        self.assertEqual(first.execution_id, duplicate.execution_id)
        self.assertEqual(second_planner.interactions, 0)

        def submit_new(_):
            planner = FakeTwoStagePlanner()
            controller = self.harness.make_controller(planner=planner, state=self.new_store())
            return self.submit(controller, key="concurrent-key").execution_id

        with ThreadPoolExecutor(max_workers=2) as pool:
            execution_ids = list(pool.map(submit_new, range(2)))
        self.assertEqual(len(set(execution_ids)), 1)
        with self.connections() as connection:
            count = connection.execute("SELECT count(*) FROM agent_runtime.executions WHERE scope_key='synthetic-user:synthetic-project'").fetchone()[0]
        self.assertEqual(count, 2)

    def test_revocation_is_persisted_as_terminal_and_prevents_publication(self):
        submitted = self.submit()
        self.harness.authorized = False
        result = self.controller.run(submitted.execution_id, question="q", worker_id="worker-a")
        self.assertEqual(result.execution.status, "blocked")
        self.assertEqual(result.execution.stop_reason, "dynamic_authorization_changed")
        self.assertIsNone(result.execution.final_output)
        with self.assertRaisesRegex(DynamicStateError, "dynamic_execution_terminal"):
            self.new_store().acquire_lease(submitted.execution_id, worker_id="worker-b")

    def test_cumulative_budget_limit_cannot_reset_after_store_restart(self):
        limited_store = self.new_store(limits=DynamicPlanningLimitsV1(max_planner_interactions=2))
        controller = self.harness.make_controller(planner=FakeTwoStagePlanner(), state=limited_store)
        submitted = self.submit(controller, key="budget-limit")
        with self.assertRaisesRegex(DynamicStateError, "dynamic_planner_limit"):
            controller.run(submitted.execution_id, question="q", worker_id="worker-a")
        reloaded = self.new_store(limits=DynamicPlanningLimitsV1(max_planner_interactions=2)).snapshot(submitted.execution_id)
        self.assertEqual(reloaded.budget.planner_interactions, 2)
        self.assertIsNone(reloaded.final_output)

    def test_unexpired_lease_cannot_be_forced_from_another_process(self):
        submitted = self.submit()
        self.store.acquire_lease(submitted.execution_id, worker_id="worker-a")
        with self.assertRaisesRegex(DynamicStateError, "dynamic_lease_unavailable"):
            self.new_store().acquire_lease(submitted.execution_id, worker_id="worker-b", force_takeover=True)

    def test_started_receipt_with_unknown_outcome_is_not_blindly_retried(self):
        submitted = self.submit(key="ambiguous-outcome")
        lease = self.store.acquire_lease(submitted.execution_id, worker_id="worker-a")
        revision = self.store.active_revision(submitted.execution_id)
        snapshot = self.store.snapshot(submitted.execution_id)
        self.store.start_step(
            lease,
            active_revision_sha256=dynamic_plan_revision_sha256(revision),
            expected_checkpoint_version=snapshot.checkpoint_version,
            step_id="rank_regions",
            now_ms=self.harness.now_ms(),
            action_name="rank_dataset_revision",
            input_payload=revision.steps[0].arguments,
            idempotency_token="d"*64,
        )
        self.db_now += timedelta(seconds=6)
        recovered = self.harness.make_controller(planner=FakeTwoStagePlanner(), state=self.new_store())
        result = recovered.run(submitted.execution_id, question="q", worker_id="worker-b", force_takeover=True)
        self.assertEqual(result.execution.status, "blocked")
        self.assertEqual(result.execution.stop_reason, "dynamic_outcome_ambiguous")
        self.assertEqual(self.harness.calls, [])

    def test_forged_observation_execution_scope_is_rejected(self):
        submitted = self.submit(key="forged-observation")
        with self.assertRaises(InjectedCrash):
            self.controller.run(submitted.execution_id, question="q", worker_id="worker-a", crash_after_receipts=1)
        lease = self.store.acquire_lease(submitted.execution_id, worker_id="worker-a")
        snapshot = self.store.snapshot(submitted.execution_id)
        observation = VerifiedDynamicObservationV1(
            execution_id=uuid.uuid4(),
            active_revision_sha256=snapshot.active_revision_sha256,
            completed_step_ids=snapshot.completed_step_ids,
            references=(),
        )
        with self.assertRaisesRegex(DynamicStateError, "dynamic_observation_scope_mismatch"):
            self.store.save_observation(
                lease,
                expected_checkpoint_version=snapshot.checkpoint_version,
                observation=observation,
            )

    def test_independent_frozen_gate_hashes_and_thresholds(self):
        root = Path(__file__).resolve().parents[2]
        folder = root / "eval" / "datasets" / "dynamic-planning-persistence-v1"
        freeze = json.loads((folder / "freeze-v1.json").read_text())
        mapping = {
            "suite_sha256": folder / "cases-v1.json",
            "policy_sha256": folder / "policy-v1.json",
            "migration_sha256": root / "migrations" / "012_dynamic_planning_runtime.sql",
            "evaluator_sha256": root / "backend" / "planning" / "dynamic_persistence_evaluation.py",
        }
        for key, path in mapping.items():
            self.assertEqual(freeze[key], sha256(path.read_bytes()).hexdigest())
        self.assertFalse(freeze["paid_execution_authorized"])
        self.assertEqual(freeze["semantic_quality_threshold"], 0.85)
        passed = DynamicPersistenceAssessment(
            case_id="flow/full_persistence", schema_valid=True,
            durable_state_valid=True, cas_fencing_valid=True,
            receipt_integrity_valid=True, authorization_valid=True,
            budget_monotonic=True, no_duplicate_execution=True,
            core_completed=True, task_completeness=2, relevance=2, clarity=2,
        )
        self.assertEqual(evaluate_dynamic_persistence((passed,)).verdict, "PASS")
        self.assertEqual(evaluate_dynamic_persistence((passed.model_copy(update={"budget_monotonic":False}),)).verdict, "FAIL")


if __name__ == "__main__":
    unittest.main()
