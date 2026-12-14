"""Local extension of the durable shell. A fourth interaction can only stop."""
import json
from typing import Literal

from psycopg import sql
from pydantic import Field

from .checkpoint_store import canonical_json_sha256 as digest
from .dynamic_models import DynamicCumulativeBudgetV1, DynamicExecutionSnapshotV1
from .dynamic_mock_store import DynamicMockCallLedger, DynamicMockStateStore, ShellCallRecordV1
from .dynamic_planner_calls import PlannerCallLedgerError, PlannerCallPersistenceSettings
from .dynamic_state import DynamicStateError


class ExtendedPolicy(PlannerCallPersistenceSettings):
    policy_version: Literal["extended-frontier-v2"] = "extended-frontier-v2"
    max_interactions: Literal[4] = 4
    max_reserved_input_tokens: int = Field(default=100000, ge=1, le=100000)
    max_reserved_output_tokens: int = Field(default=3200, ge=1, le=3200)
    max_reserved_cost_microusd: int = Field(default=20000, ge=1, le=20000)


class ExtendedRecord(ShellCallRecordV1):
    record_version: Literal["extended-call-v2"] = "extended-call-v2"
    interaction_number: int = Field(ge=1, le=4)


class StopBudget(DynamicCumulativeBudgetV1):
    budget_version: Literal["extended-stop-v2"] = "extended-stop-v2"
    planner_interactions: Literal[4]
    replans: Literal[2]
    plan_revisions: Literal[3]
    steps_accepted: Literal[3]
    tool_attempts: Literal[3]
    tool_executions: Literal[3]
    input_tokens: int = Field(ge=1, le=100000)
    output_tokens: Literal[3200]
    estimated_cost_microusd: Literal[20000]


class StopSnapshot(DynamicExecutionSnapshotV1):
    snapshot_version: Literal["extended-stop-snapshot-v2"] = "extended-stop-snapshot-v2"
    active_revision_number: Literal[3]
    budget: StopBudget


class ExtendedState(DynamicMockStateStore):
    @staticmethod
    def _snapshot(payload):
        if payload["snapshot"]["snapshot_version"] == "extended-stop-snapshot-v2":
            return StopSnapshot.model_validate_json(json.dumps(payload["snapshot"]))
        return DynamicMockStateStore._snapshot(payload)

    def _latest_payload(self, connection, execution_id, *, lock=False):
        query = sql.SQL(
            "SELECT agent_state,state_sha256,sequence FROM {} WHERE execution_id=%s "
            "ORDER BY sequence DESC LIMIT 1").format(self._table("checkpoints"))
        if lock:
            query += sql.SQL(" FOR UPDATE")
        row = connection.execute(query, (execution_id,)).fetchone()
        if (not row or digest(row[0]) != row[1]
                or row[0]["snapshot"]["checkpoint_version"] != row[2]
                or row[0]["snapshot"]["execution_id"] != str(execution_id)):
            raise DynamicStateError("extended_checkpoint_integrity")
        return row[0]

    def _next_budget(self, budget, started_ms, now_ms, **updates):
        if any(updates.get(name, 0) > 3 for name in ("steps_accepted", "tool_attempts", "tool_executions")):
            raise DynamicStateError("extended_tool_limit")
        if not isinstance(budget, StopBudget):
            return super()._next_budget(budget, started_ms, now_ms, **updates)
        # No new work after the final reservation, even on crash recovery.
        if updates:
            raise DynamicStateError("extended_closed_frontier")
        elapsed = max(budget.elapsed_ms, now_ms - started_ms)
        if now_ms < started_ms or elapsed > self.limits.max_elapsed_ms:
            raise DynamicStateError("dynamic_time_limit")
        return budget.model_copy(update={"elapsed_ms": elapsed})


class ExtendedLedger(DynamicMockCallLedger):
    def reserve_call(self, **kwargs):
        if not isinstance(self.settings, ExtendedPolicy):
            raise PlannerCallLedgerError("extended_policy_required")
        if kwargs["interaction_number"] != kwargs["revision_number"] + 1:
            raise PlannerCallLedgerError("extended_call_sequence")
        return super().reserve_call(**kwargs)

    @staticmethod
    def _record(row):
        data = dict(zip(DynamicMockCallLedger._columns().split(","), row))
        data["draft"] = data.pop("draft_json")
        return ExtendedRecord(**data)

    @staticmethod
    def _budget(prior, **changes):
        if changes.get("planner_interactions") != 4:
            return DynamicMockCallLedger._budget(prior, **changes)
        values = prior.model_dump(exclude={"budget_version"})
        values.update(changes)
        result = StopBudget(**values)
        if prior.planner_interactions != 3 or not result.dominates(prior):
            raise PlannerCallLedgerError("extended_budget_regression")
        return result

    def _checkpoint(self, connection, row, payload, snapshot):
        if isinstance(snapshot.budget, StopBudget):
            snapshot = StopSnapshot(**snapshot.model_dump(exclude={"snapshot_version"}))
        return super()._checkpoint(connection, row, payload, snapshot)

    def _guard(self, conn, lease, version):
        # The pinned v1 guard decodes v1 snapshots only. Lock before inspecting
        # either shape and reconcile the persisted counters against all calls.
        row = conn.execute(sql.SQL(
            "SELECT state_version,lease_owner,lease_expires_at,lease_fencing_token FROM {} "
            "WHERE execution_id=%s FOR UPDATE").format(self._table("executions")),
            (lease.execution_id,)).fetchone()
        if (not row or row[1] != lease.worker_id or row[3] != lease.fencing_token
                or not row[2] or row[2] <= self.clock()):
            raise PlannerCallLedgerError("planner_call_stale_fence")
        if row[0] != version:
            raise PlannerCallLedgerError("planner_call_checkpoint_conflict")
        checkpoint = conn.execute(sql.SQL(
            "SELECT agent_state,state_sha256,sequence FROM {} WHERE execution_id=%s "
            "ORDER BY sequence DESC LIMIT 1 FOR UPDATE").format(self._table("checkpoints")),
            (lease.execution_id,)).fetchone()
        if not checkpoint or digest(checkpoint[0]) != checkpoint[1] or checkpoint[2] != version:
            raise PlannerCallLedgerError("extended_checkpoint_integrity")
        snapshot = ExtendedState._snapshot(checkpoint[0])
        if (snapshot.checkpoint_version != version or snapshot.status not in {"pending", "running"}
                or snapshot.execution_id != lease.execution_id
                or snapshot.fencing_token != lease.fencing_token):
            raise PlannerCallLedgerError("planner_call_checkpoint_invalid")
        totals = conn.execute(sql.SQL(
            "SELECT count(*),coalesce(sum(reserved_input_tokens),0),"
            "coalesce(sum(reserved_output_tokens),0),coalesce(sum(reserved_cost_microusd),0) "
            "FROM {} WHERE execution_id=%s").format(self._table("dynamic_planner_calls")),
            (lease.execution_id,)).fetchone()
        b = snapshot.budget
        if totals != (b.planner_interactions, b.input_tokens, b.output_tokens, b.estimated_cost_microusd):
            raise PlannerCallLedgerError("extended_budget_integrity")
        return row, checkpoint[0], snapshot
