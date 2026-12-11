"""PV2-05a.5 durable Planner-call ledger on isolated PostgreSQL."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid

import psycopg
from psycopg import sql

from backend.planning.dynamic_controller import FakeTwoStagePlanner
from backend.planning.dynamic_planner_calls import (
    DynamicPlannerCallStore,
    PlannerCallLedgerError,
    PlannerCallPersistenceSettings,
)
from backend.planning.dynamic_postgres_store import PostgresDynamicStateStore
from backend.planning.dynamic_worker_runtime import (
    DynamicWorkerRuntime,
    DynamicWorkerSettingsV1,
)
from scripts.migrate import apply_migrations, connect_kwargs


HASH_A = "a" * 64
HASH_B = "b" * 64
HASH_C = "c" * 64
HASH_D = "d" * 64


class DynamicPlannerCallDatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = connect_kwargs()
        cls.database_name = "eac_test_dynamic_planner_calls_" + uuid.uuid4().hex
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
        from tests.test_dynamic_planning_loop import DynamicPlanningLoopTests

        self.db_now = datetime(2026, 12, 2, 1, 0, tzinfo=UTC)
        self.authorized = True
        self.harness = DynamicPlanningLoopTests(methodName="runTest")
        self.harness.setUp()
        self.runtime = PostgresDynamicStateStore(
            self.connections,
            idempotency_secret=b"pv2-05a5-isolated-test-secret-32-bytes-minimum",
            clock=lambda: self.db_now,
            lease_ttl_seconds=5,
        )
        controller = self.harness.make_controller(planner=FakeTwoStagePlanner(), state=self.runtime)
        submitted = controller.submit(
            question="Find the top region, then calculate its revenue.",
            scope_key="synthetic-user:synthetic-project",
            idempotency_key="planner-call-test",
        )
        self.execution_id = submitted.execution_id
        self.lease = self.runtime.acquire_lease(self.execution_id, worker_id="worker-a")
        self.ledger = self.new_ledger()

    def new_ledger(self, **overrides):
        settings = PlannerCallPersistenceSettings(enabled=True, **overrides)
        return DynamicPlannerCallStore(
            self.connections,
            authorization_check=lambda execution_id: self.authorized and execution_id == self.execution_id,
            settings=settings,
            clock=lambda: self.db_now,
        )

    def version(self):
        return self.runtime.snapshot(self.execution_id).checkpoint_version

    def reserve(self, *, interaction=1, request=HASH_A, input_tokens=100, output_tokens=50, cost=1000):
        return self.ledger.reserve_call(
            execution_id=self.execution_id,
            revision_number=1,
            interaction_number=interaction,
            request_sha256=request,
            prompt_sha256=HASH_B,
            model_config_sha256=HASH_C,
            reserved_input_tokens=input_tokens,
            reserved_output_tokens=output_tokens,
            reserved_cost_microusd=cost,
            lease=self.lease,
            expected_checkpoint_version=self.version(),
        )

    def complete(self, call_id):
        return self.ledger.complete_call(
            call_id,
            response_sha256=HASH_D,
            draft_json={"decision": "stop", "reason": "synthetic"},
            finish_reason="stop",
            input_tokens=90,
            output_tokens=30,
            actual_cost_microusd=800,
            lease=self.lease,
            expected_checkpoint_version=self.version(),
        )

    def test_migration_is_versioned_private_and_history_is_unchanged(self):
        with self.connections() as connection:
            applied = connection.execute(
                "SELECT name FROM app_migrations.applied ORDER BY applied_at, name"
            ).fetchall()
            privileges = connection.execute(
                "SELECT has_table_privilege('public','agent_runtime.dynamic_planner_calls','SELECT'), "
                "has_table_privilege('public','agent_runtime.dynamic_planner_call_reconciliations','SELECT')"
            ).fetchone()
        names = [row[0] for row in applied]
        self.assertEqual(names[11:13], ["012_dynamic_planning_runtime.sql", "013_dynamic_planner_calls.sql"])
        self.assertEqual(names[13:], ["014_dynamic_execution_shell.sql"])
        self.assertEqual(privileges, (False, False))

    def test_reservation_is_atomic_with_checkpoint_and_cumulative_budget(self):
        before = self.runtime.snapshot(self.execution_id)
        call = self.reserve()
        after = self.runtime.snapshot(self.execution_id)
        self.assertEqual(call.state, "reserved")
        self.assertEqual(after.checkpoint_version, before.checkpoint_version + 1)
        self.assertEqual(after.budget.input_tokens, before.budget.input_tokens + 100)
        self.assertEqual(after.budget.output_tokens, before.budget.output_tokens + 50)
        self.assertEqual(after.budget.estimated_cost_microusd, before.budget.estimated_cost_microusd + 1000)

    def test_same_identity_deduplicates_and_different_payload_conflicts(self):
        first = self.reserve()
        duplicate = self.reserve()
        self.assertEqual(first.call_id, duplicate.call_id)
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_identity_conflict"):
            self.reserve(request=HASH_D)

    def test_concurrent_same_interaction_creates_one_reservation(self):
        version = self.version()

        def reserve(_):
            ledger = self.new_ledger()
            try:
                call = ledger.reserve_call(
                    execution_id=self.execution_id, revision_number=1, interaction_number=1,
                    request_sha256=HASH_A, prompt_sha256=HASH_B, model_config_sha256=HASH_C,
                    reserved_input_tokens=100, reserved_output_tokens=50, reserved_cost_microusd=1000,
                    lease=self.lease, expected_checkpoint_version=version,
                )
                return ("ok", str(call.call_id))
            except PlannerCallLedgerError as exc:
                return (exc.code, None)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(reserve, range(2)))
        self.assertEqual(sum(item[0] == "ok" for item in results), 1)
        self.assertEqual(sum(item[0] == "planner_call_checkpoint_conflict" for item in results), 1)
        with self.connections() as connection:
            count = connection.execute(
                "SELECT count(*) FROM agent_runtime.dynamic_planner_calls WHERE execution_id=%s",
                (self.execution_id,),
            ).fetchone()[0]
        self.assertEqual(count, 1)

    def test_completed_call_is_integrity_checked_and_replay_safe(self):
        reserved = self.reserve()
        completed = self.complete(reserved.call_id)
        self.assertEqual(completed.state, "completed")
        self.assertEqual(self.ledger.usable_draft(reserved.call_id)["decision"], "stop")
        replay = self.complete(reserved.call_id)
        self.assertEqual(replay.call_id, reserved.call_id)
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_completion_conflict"):
            self.ledger.complete_call(
                reserved.call_id, response_sha256=HASH_A, draft_json={"decision":"stop"},
                finish_reason="stop", input_tokens=90, output_tokens=30, actual_cost_microusd=800,
                lease=self.lease, expected_checkpoint_version=self.version(),
            )

    def test_actual_usage_cannot_exceed_pre_reserved_budget(self):
        reserved = self.reserve()
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_actual_exceeds_reserve"):
            self.ledger.complete_call(
                reserved.call_id, response_sha256=HASH_D, draft_json={"decision":"stop"},
                finish_reason="stop", input_tokens=101, output_tokens=30, actual_cost_microusd=800,
                lease=self.lease, expected_checkpoint_version=self.version(),
            )
        self.assertEqual(self.ledger.get_call(reserved.call_id).state, "reserved")
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_usage_invalid"):
            self.ledger.complete_call(
                reserved.call_id, response_sha256=HASH_D, draft_json={"decision":"stop"},
                finish_reason="stop", input_tokens=-1, output_tokens=30,
                actual_cost_microusd=800, lease=self.lease,
                expected_checkpoint_version=self.version(),
            )

    def test_unknown_outcome_is_not_retried_and_requires_reconciliation(self):
        reserved = self.reserve()
        ambiguous = self.ledger.mark_call_ambiguous(
            reserved.call_id, safe_error_code="provider_outcome_unknown", lease=self.lease,
            expected_checkpoint_version=self.version(),
        )
        self.assertEqual(ambiguous.state, "ambiguous")
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_not_completable"):
            self.complete(reserved.call_id)
        duplicate = self.reserve()
        self.assertEqual(duplicate.state, "ambiguous")
        reconciled = self.ledger.reconcile_call(
            reserved.call_id, decision="confirmed_completed_unusable", evidence_sha256=HASH_A,
            actor_id="service-reconciler", lease=self.lease,
            expected_checkpoint_version=self.version(),
        )
        self.assertEqual(reconciled.state, "reconciled_unusable")
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_draft_unusable"):
            self.ledger.usable_draft(reserved.call_id)

    def test_failure_is_terminal_and_cannot_be_blindly_retried(self):
        reserved = self.reserve()
        failed = self.ledger.fail_call(
            reserved.call_id, safe_error_code="provider_rejected", lease=self.lease,
            expected_checkpoint_version=self.version(),
        )
        self.assertEqual(failed.state, "failed")
        self.assertEqual(self.reserve().state, "failed")
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_not_completable"):
            self.complete(reserved.call_id)

    def test_stale_cas_and_fencing_are_rejected_after_takeover(self):
        stale_version = self.version()
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_checkpoint_conflict"):
            self.ledger.reserve_call(
                execution_id=self.execution_id, revision_number=1, interaction_number=1,
                request_sha256=HASH_A,prompt_sha256=HASH_B,model_config_sha256=HASH_C,
                reserved_input_tokens=1,reserved_output_tokens=1,reserved_cost_microusd=1,
                lease=self.lease,expected_checkpoint_version=stale_version - 1,
            )
        self.db_now += timedelta(seconds=6)
        new_lease = self.runtime.acquire_lease(self.execution_id, worker_id="worker-b")
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_stale_fence"):
            self.ledger.reserve_call(
                execution_id=self.execution_id, revision_number=1, interaction_number=1,
                request_sha256=HASH_A,prompt_sha256=HASH_B,model_config_sha256=HASH_C,
                reserved_input_tokens=1,reserved_output_tokens=1,reserved_cost_microusd=1,
                lease=self.lease,expected_checkpoint_version=self.version(),
            )
        self.assertGreater(new_lease.fencing_token, self.lease.fencing_token)

    def test_revocation_blocks_reservation_and_completion_publication(self):
        self.authorized = False
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_not_authorized"):
            self.reserve()
        self.authorized = True
        reserved = self.reserve()
        self.authorized = False
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_not_authorized"):
            self.complete(reserved.call_id)
        self.assertEqual(self.ledger.get_call(reserved.call_id).state, "reserved")

        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_not_authorized"):
            self.ledger.fail_call(
                reserved.call_id,
                safe_error_code="provider_rejected",
                lease=self.lease,
                expected_checkpoint_version=self.version(),
            )
        self.assertEqual(self.ledger.get_call(reserved.call_id).state, "reserved")

        self.authorized = True
        completed = self.complete(reserved.call_id)
        self.authorized = False
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_not_authorized"):
            self.ledger.usable_draft(completed.call_id)

    def test_budget_limits_survive_new_store_and_process_restart(self):
        self.reserve(input_tokens=100, output_tokens=50, cost=1000)
        restarted = self.new_ledger(max_reserved_input_tokens=100)
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_input_budget"):
            restarted.reserve_call(
                execution_id=self.execution_id,revision_number=1,interaction_number=2,
                request_sha256=HASH_D,prompt_sha256=HASH_B,model_config_sha256=HASH_C,
                reserved_input_tokens=1,reserved_output_tokens=1,reserved_cost_microusd=1,
                lease=self.lease,expected_checkpoint_version=self.version(),
            )
        script = """
from contextlib import contextmanager
import json, os, psycopg
from uuid import UUID
from backend.planning.dynamic_planner_calls import DynamicPlannerCallStore, PlannerCallPersistenceSettings
from scripts.migrate import connect_kwargs
@contextmanager
def connections():
    connection=psycopg.connect(**connect_kwargs())
    try: yield connection
    finally: connection.close()
store=DynamicPlannerCallStore(connections,authorization_check=lambda _: True,settings=PlannerCallPersistenceSettings(enabled=True))
call=store.get_call(UUID(os.environ['PLANNER_CALL_ID']))
print(json.dumps({'state':call.state,'input':call.reserved_input_tokens},sort_keys=True))
"""
        call = self.ledger.get_call(next(iter(self._call_ids())))
        environment = dict(os.environ)
        environment["POSTGRES_DB"] = self.database_name
        environment["PLANNER_CALL_ID"] = str(call.call_id)
        completed = subprocess.run(
            [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[2],
            env=environment, check=True, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(json.loads(completed.stdout), {"input":100,"state":"reserved"})

    def test_heartbeat_reconciles_planner_reservation_checkpoint_race(self):
        """A Planner reservation may advance CAS between heartbeat read/write."""

        worker = DynamicWorkerRuntime(
            controller=object(),
            store=self.runtime,
            settings=DynamicWorkerSettingsV1(
                enabled=True,
                heartbeat_interval_ms=50,
                operation_timeout_ms=1_000,
            ),
        )
        original_renew = self.runtime.renew_lease
        calls = 0

        def reserve_then_renew(lease, *, expected_checkpoint_version):
            nonlocal calls
            calls += 1
            if calls == 1:
                self.reserve()
            return original_renew(
                lease,
                expected_checkpoint_version=expected_checkpoint_version,
            )

        self.runtime.renew_lease = reserve_then_renew
        renewed, counted = worker._heartbeat_with_one_cas_refresh(self.lease)
        snapshot = self.runtime.snapshot(self.execution_id)
        self.assertEqual(renewed, self.lease)
        self.assertTrue(counted)
        self.assertEqual(calls, 2)
        self.assertEqual(snapshot.budget.planner_interactions, 2)
        self.assertEqual(snapshot.budget.input_tokens, 100)
        self.assertEqual(snapshot.budget.output_tokens, 50)
        self.assertEqual(snapshot.budget.estimated_cost_microusd, 1000)

    def test_takeover_and_reconciliation_preserve_reserved_budget(self):
        reserved = self.reserve()
        ambiguous = self.ledger.mark_call_ambiguous(
            reserved.call_id,
            safe_error_code="provider_outcome_unknown",
            lease=self.lease,
            expected_checkpoint_version=self.version(),
        )
        budget_before = self.runtime.snapshot(self.execution_id).budget
        self.db_now += timedelta(seconds=6)
        replacement = self.runtime.acquire_lease(
            self.execution_id,
            worker_id="worker-b",
        )
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_stale_fence"):
            self.ledger.reconcile_call(
                ambiguous.call_id,
                decision="confirmed_completed_unusable",
                evidence_sha256=HASH_A,
                actor_id="service-reconciler",
                lease=self.lease,
                expected_checkpoint_version=self.version(),
            )
        reconciled = self.ledger.reconcile_call(
            ambiguous.call_id,
            decision="confirmed_completed_unusable",
            evidence_sha256=HASH_A,
            actor_id="service-reconciler",
            lease=replacement,
            expected_checkpoint_version=self.version(),
        )
        self.assertEqual(reconciled.state, "reconciled_unusable")
        self.assertEqual(self.runtime.snapshot(self.execution_id).budget, budget_before)
        with self.assertRaisesRegex(PlannerCallLedgerError, "planner_call_draft_unusable"):
            self.ledger.usable_draft(reserved.call_id)

    def _call_ids(self):
        with self.connections() as connection:
            return [row[0] for row in connection.execute(
                "SELECT call_id FROM agent_runtime.dynamic_planner_calls WHERE execution_id=%s",
                (self.execution_id,),
            ).fetchall()]


class DynamicPlannerCallOfflineTests(unittest.TestCase):
    def test_default_is_disabled_and_no_provider_transport_exists(self):
        self.assertFalse(PlannerCallPersistenceSettings().enabled)
        self.assertFalse(hasattr(DynamicPlannerCallStore, "invoke"))


if __name__ == "__main__":
    unittest.main()
