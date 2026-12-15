"""Durable, default-off Planner-call ledger for bounded dynamic planning.

This module persists call identity, conservative budget reservation, safe
completion evidence and reconciliation.  It never invokes a provider.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime, timezone
import json
import re
from typing import Callable, Literal
from uuid import UUID, uuid4

import psycopg
from psycopg import sql
from pydantic import Field, model_validator

from backend.product_facade.models import ProductContract
from .checkpoint_store import canonical_json_sha256
from .dynamic_models import DynamicCumulativeBudgetV1, DynamicExecutionSnapshotV1, DynamicLeaseV1
from .dynamic_state import DynamicStateError


ConnectionFactory = Callable[[], AbstractContextManager[psycopg.Connection]]
AuthorizationCheck = Callable[[UUID], bool]
HEX = r"^[0-9a-f]{64}$"


class PlannerCallPersistenceSettings(ProductContract):
    enabled: bool = False
    policy_version: Literal["dynamic-planner-call-policy-v1"] = "dynamic-planner-call-policy-v1"
    max_interactions: int = Field(default=3, ge=1, le=3)
    max_reserved_input_tokens: int = Field(default=12_000, ge=1, le=100_000)
    max_reserved_output_tokens: int = Field(default=3_600, ge=1, le=20_000)
    max_reserved_cost_microusd: int = Field(default=20_000, ge=1, le=1_000_000)
    max_draft_bytes: int = Field(default=65_536, ge=256, le=262_144)


class PlannerCallRecord(ProductContract):
    record_version: Literal["dynamic-planner-call-record-v1"] = "dynamic-planner-call-record-v1"
    call_id: UUID
    execution_id: UUID
    revision_number: int = Field(ge=1, le=3)
    interaction_number: int = Field(ge=1, le=3)
    request_sha256: str = Field(pattern=HEX)
    prompt_sha256: str = Field(pattern=HEX)
    model_config_sha256: str = Field(pattern=HEX)
    state: Literal["reserved","completed","failed","ambiguous","reconciled_failed","reconciled_unusable"]
    reserved_input_tokens: int = Field(ge=0)
    reserved_output_tokens: int = Field(ge=0)
    reserved_cost_microusd: int = Field(ge=0)
    response_sha256: str | None = Field(default=None, pattern=HEX)
    draft: dict | None = None
    draft_sha256: str | None = Field(default=None, pattern=HEX)
    finish_reason: str | None = Field(default=None, min_length=1, max_length=40)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    actual_cost_microusd: int | None = Field(default=None, ge=0)
    safe_error_code: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,79}$")
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def coherent(self):
        completed = self.state == "completed"
        fields = (self.response_sha256,self.draft,self.draft_sha256,self.finish_reason,
                  self.input_tokens,self.output_tokens,self.actual_cost_microusd)
        if completed != all(item is not None for item in fields):
            raise ValueError("completed Planner call evidence is incomplete")
        if completed and self.safe_error_code is not None:
            raise ValueError("completed Planner call cannot contain an error")
        return self


class PlannerCallLedgerError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class DynamicPlannerCallStore:
    def __init__(self, connection_factory: ConnectionFactory, *, authorization_check: AuthorizationCheck,
                 settings: PlannerCallPersistenceSettings | None = None,
                 schema: str = "agent_runtime", clock: Callable[[], datetime] | None = None):
        self.settings = settings or PlannerCallPersistenceSettings()
        if not self.settings.enabled: raise ValueError("dynamic_planner_call_persistence_disabled")
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema): raise ValueError("invalid runtime schema")
        self.connections=connection_factory; self.authorized=authorization_check; self.schema=schema
        self.clock=clock or (lambda: datetime.now(timezone.utc))

    def _table(self,name): return sql.Identifier(self.schema,name)

    def reserve_call(self, *, execution_id, revision_number, interaction_number,
                     request_sha256, prompt_sha256, model_config_sha256,
                     reserved_input_tokens, reserved_output_tokens, reserved_cost_microusd,
                     lease, expected_checkpoint_version):
        self._validate_hashes(request_sha256,prompt_sha256,model_config_sha256)
        if lease.execution_id != execution_id: raise PlannerCallLedgerError("planner_call_lease_scope_mismatch")
        if not 1 <= interaction_number <= self.settings.max_interactions: raise PlannerCallLedgerError("planner_call_interaction_limit")
        if reserved_input_tokens < 0 or reserved_output_tokens < 0 or reserved_cost_microusd < 0: raise PlannerCallLedgerError("planner_call_reserve_invalid")
        now=self.clock(); call_id=uuid4()
        with self.connections() as connection:
            with connection.transaction():
                row,payload,snapshot=self._guard(connection,lease,expected_checkpoint_version)
                if not self.authorized(execution_id): raise PlannerCallLedgerError("planner_call_not_authorized")
                existing=connection.execute(sql.SQL("SELECT {} FROM {} WHERE execution_id=%s AND revision_number=%s AND interaction_number=%s FOR UPDATE").format(sql.SQL(self._columns()),self._table("dynamic_planner_calls")),(execution_id,revision_number,interaction_number)).fetchone()
                identity=(request_sha256,prompt_sha256,model_config_sha256,reserved_input_tokens,reserved_output_tokens,reserved_cost_microusd)
                if existing:
                    record=self._record(existing)
                    actual=(record.request_sha256,record.prompt_sha256,record.model_config_sha256,record.reserved_input_tokens,record.reserved_output_tokens,record.reserved_cost_microusd)
                    if actual != identity: raise PlannerCallLedgerError("planner_call_identity_conflict")
                    return record
                active=connection.execute(sql.SQL("SELECT revision_number FROM {} WHERE execution_id=%s ORDER BY revision_number DESC LIMIT 1").format(self._table("dynamic_plan_revisions")),(execution_id,)).fetchone()
                if active is None or active[0] != revision_number: raise PlannerCallLedgerError("planner_call_revision_inactive")
                totals=connection.execute(sql.SQL("SELECT coalesce(sum(reserved_input_tokens),0),coalesce(sum(reserved_output_tokens),0),coalesce(sum(reserved_cost_microusd),0),count(*) FROM {} WHERE execution_id=%s").format(self._table("dynamic_planner_calls")),(execution_id,)).fetchone()
                if totals[3] >= self.settings.max_interactions: raise PlannerCallLedgerError("planner_call_interaction_limit")
                if totals[0]+reserved_input_tokens > self.settings.max_reserved_input_tokens: raise PlannerCallLedgerError("planner_call_input_budget")
                if totals[1]+reserved_output_tokens > self.settings.max_reserved_output_tokens: raise PlannerCallLedgerError("planner_call_output_budget")
                if totals[2]+reserved_cost_microusd > self.settings.max_reserved_cost_microusd: raise PlannerCallLedgerError("planner_call_cost_budget")
                budget=self._budget(snapshot.budget,planner_interactions=snapshot.budget.planner_interactions+1,input_tokens=snapshot.budget.input_tokens+reserved_input_tokens,output_tokens=snapshot.budget.output_tokens+reserved_output_tokens,estimated_cost_microusd=snapshot.budget.estimated_cost_microusd+reserved_cost_microusd)
                connection.execute(sql.SQL("INSERT INTO {} (call_id,execution_id,revision_number,interaction_number,request_sha256,prompt_sha256,model_config_sha256,state,reserved_input_tokens,reserved_output_tokens,reserved_cost_microusd,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,'reserved',%s,%s,%s,%s,%s)").format(self._table("dynamic_planner_calls")),(call_id,execution_id,revision_number,interaction_number,request_sha256,prompt_sha256,model_config_sha256,reserved_input_tokens,reserved_output_tokens,reserved_cost_microusd,now,now))
                self._checkpoint(connection,row,payload,snapshot.model_copy(update={"budget":budget}))
                return self.get_call(call_id, connection=connection)

    def complete_call(self, call_id, *, response_sha256, draft_json, finish_reason,
                      input_tokens, output_tokens, actual_cost_microusd,
                      lease, expected_checkpoint_version):
        self._validate_hashes(response_sha256)
        if not isinstance(draft_json, dict):
            raise PlannerCallLedgerError("planner_call_draft_invalid")
        if not isinstance(finish_reason, str) or not 1 <= len(finish_reason) <= 40:
            raise PlannerCallLedgerError("planner_call_finish_reason_invalid")
        if any(
            not isinstance(value, int) or isinstance(value, bool) or value < 0
            for value in (input_tokens, output_tokens, actual_cost_microusd)
        ):
            raise PlannerCallLedgerError("planner_call_usage_invalid")
        encoded=json.dumps(draft_json,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
        if len(encoded)>self.settings.max_draft_bytes: raise PlannerCallLedgerError("planner_call_draft_too_large")
        draft_sha=canonical_json_sha256(draft_json); now=self.clock()
        with self.connections() as connection:
            with connection.transaction():
                row,payload,snapshot=self._guard(connection,lease,expected_checkpoint_version)
                if not self.authorized(lease.execution_id): raise PlannerCallLedgerError("planner_call_not_authorized")
                record=self._locked_call(connection,call_id)
                if record.execution_id != lease.execution_id: raise PlannerCallLedgerError("planner_call_scope_mismatch")
                identity=(response_sha256,draft_sha,finish_reason,input_tokens,output_tokens,actual_cost_microusd)
                if record.state=="completed":
                    actual=(record.response_sha256,record.draft_sha256,record.finish_reason,record.input_tokens,record.output_tokens,record.actual_cost_microusd)
                    if actual!=identity: raise PlannerCallLedgerError("planner_call_completion_conflict")
                    return record
                if record.state!="reserved": raise PlannerCallLedgerError("planner_call_not_completable")
                if input_tokens>record.reserved_input_tokens or output_tokens>record.reserved_output_tokens or actual_cost_microusd>record.reserved_cost_microusd: raise PlannerCallLedgerError("planner_call_actual_exceeds_reserve")
                connection.execute(sql.SQL("UPDATE {} SET state='completed',response_sha256=%s,draft_json=%s,draft_sha256=%s,finish_reason=%s,input_tokens=%s,output_tokens=%s,actual_cost_microusd=%s,updated_at=%s WHERE call_id=%s").format(self._table("dynamic_planner_calls")),(response_sha256,json.dumps(draft_json),draft_sha,finish_reason,input_tokens,output_tokens,actual_cost_microusd,now,call_id))
                self._checkpoint(connection,row,payload,snapshot)
                return self.get_call(call_id,connection=connection)

    def fail_call(self, call_id, *, safe_error_code, lease, expected_checkpoint_version):
        return self._terminal_call(call_id,"failed",safe_error_code,lease,expected_checkpoint_version)

    def mark_call_ambiguous(self, call_id, *, safe_error_code, lease, expected_checkpoint_version):
        return self._terminal_call(call_id,"ambiguous",safe_error_code,lease,expected_checkpoint_version)

    def _terminal_call(self,call_id,state,error,lease,version):
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,79}",error): raise PlannerCallLedgerError("planner_call_error_invalid")
        now=self.clock()
        with self.connections() as connection:
            with connection.transaction():
                row,payload,snapshot=self._guard(connection,lease,version)
                if not self.authorized(lease.execution_id):
                    raise PlannerCallLedgerError("planner_call_not_authorized")
                record=self._locked_call(connection,call_id)
                if record.execution_id!=lease.execution_id: raise PlannerCallLedgerError("planner_call_scope_mismatch")
                if record.state==state and record.safe_error_code==error: return record
                if record.state!="reserved": raise PlannerCallLedgerError("planner_call_not_terminalizable")
                connection.execute(sql.SQL("UPDATE {} SET state=%s,safe_error_code=%s,updated_at=%s WHERE call_id=%s").format(self._table("dynamic_planner_calls")),(state,error,now,call_id))
                self._checkpoint(connection,row,payload,snapshot)
                return self.get_call(call_id,connection=connection)

    def reconcile_call(self, call_id, *, decision, evidence_sha256, actor_id, lease, expected_checkpoint_version):
        self._validate_hashes(evidence_sha256)
        if decision not in {"confirmed_failed","confirmed_completed_unusable"}: raise PlannerCallLedgerError("planner_call_reconciliation_invalid")
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,127}",actor_id): raise PlannerCallLedgerError("planner_call_actor_invalid")
        now=self.clock()
        with self.connections() as connection:
            with connection.transaction():
                row,payload,snapshot=self._guard(connection,lease,expected_checkpoint_version)
                if not self.authorized(lease.execution_id): raise PlannerCallLedgerError("planner_call_not_authorized")
                record=self._locked_call(connection,call_id)
                if record.execution_id!=lease.execution_id: raise PlannerCallLedgerError("planner_call_scope_mismatch")
                target="reconciled_failed" if decision=="confirmed_failed" else "reconciled_unusable"
                existing=connection.execute(sql.SQL("SELECT decision,evidence_sha256,actor_id FROM {} WHERE call_id=%s FOR UPDATE").format(self._table("dynamic_planner_call_reconciliations")),(call_id,)).fetchone()
                if existing:
                    if existing!=(decision,evidence_sha256,actor_id): raise PlannerCallLedgerError("planner_call_reconciliation_conflict")
                    return record
                if record.state not in {"reserved","ambiguous"}: raise PlannerCallLedgerError("planner_call_not_reconcilable")
                connection.execute(sql.SQL("INSERT INTO {} (reconciliation_id,call_id,decision,evidence_sha256,actor_id,created_at) VALUES (%s,%s,%s,%s,%s,%s)").format(self._table("dynamic_planner_call_reconciliations")),(uuid4(),call_id,decision,evidence_sha256,actor_id,now))
                connection.execute(sql.SQL("UPDATE {} SET state=%s,safe_error_code='planner_call_reconciled',updated_at=%s WHERE call_id=%s").format(self._table("dynamic_planner_calls")),(target,now,call_id))
                self._checkpoint(connection,row,payload,snapshot)
                return self.get_call(call_id,connection=connection)

    def usable_draft(self, call_id):
        record=self.get_call(call_id)
        if not self.authorized(record.execution_id):
            raise PlannerCallLedgerError("planner_call_not_authorized")
        if record.state!="completed" or record.draft is None or canonical_json_sha256(record.draft)!=record.draft_sha256: raise PlannerCallLedgerError("planner_call_draft_unusable")
        return record.draft

    def get_call(self,call_id,*,connection=None):
        if connection is None:
            with self.connections() as owned: return self.get_call(call_id,connection=owned)
        row=connection.execute(sql.SQL("SELECT {} FROM {} WHERE call_id=%s").format(sql.SQL(self._columns()),self._table("dynamic_planner_calls")),(call_id,)).fetchone()
        if row is None: raise PlannerCallLedgerError("planner_call_not_found")
        return self._record(row)

    def _guard(self,connection,lease,version):
        row=connection.execute(sql.SQL("SELECT state_version,lease_owner,lease_expires_at,lease_fencing_token FROM {} WHERE execution_id=%s FOR UPDATE").format(self._table("executions")),(lease.execution_id,)).fetchone()
        if row is None: raise PlannerCallLedgerError("planner_call_execution_not_found")
        if row[1]!=lease.worker_id or row[3]!=lease.fencing_token or row[2] is None or row[2]<=self.clock(): raise PlannerCallLedgerError("planner_call_stale_fence")
        if row[0]!=version: raise PlannerCallLedgerError("planner_call_checkpoint_conflict")
        payload=connection.execute(sql.SQL("SELECT agent_state FROM {} WHERE execution_id=%s ORDER BY sequence DESC LIMIT 1 FOR UPDATE").format(self._table("checkpoints")),(lease.execution_id,)).fetchone()[0]
        snapshot=DynamicExecutionSnapshotV1.model_validate_json(json.dumps(payload["snapshot"],sort_keys=True))
        if snapshot.checkpoint_version!=version or snapshot.status not in {"pending","running"}: raise PlannerCallLedgerError("planner_call_checkpoint_invalid")
        self._live_time(row[2])
        return row,payload,snapshot

    def _live_time(self, expires):
        now = self.clock()
        if expires is None or now >= expires:
            raise PlannerCallLedgerError("planner_call_stale_fence")
        return now

    def _checkpoint(self,connection,row,payload,snapshot):
        version=row[0]+1; updated=snapshot.model_copy(update={"checkpoint_version":version,"lease_owner":row[1],"fencing_token":row[3]})
        state={**payload,"snapshot":updated.model_dump(mode="json")}
        now = self._live_time(row[2])
        cursor=connection.execute(sql.SQL("UPDATE {} SET state_version=%s,checkpoint_sequence=%s,updated_at=%s WHERE execution_id=%s AND state_version=%s AND lease_owner=%s AND lease_fencing_token=%s AND lease_expires_at>%s").format(self._table("executions")),(version,version,now,updated.execution_id,row[0],row[1],row[3],now))
        if cursor.rowcount!=1: raise PlannerCallLedgerError("planner_call_checkpoint_conflict")
        connection.execute(sql.SQL("INSERT INTO {} (execution_id,sequence,state_version,execution_status,agent_state,state_sha256,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)").format(self._table("checkpoints")),(updated.execution_id,version,version,"running",json.dumps(state),canonical_json_sha256(state),now))
        self._live_time(row[2])

    @staticmethod
    def _budget(prior,**changes):
        values=prior.model_dump(mode="python"); values.update(changes); result=DynamicCumulativeBudgetV1(**values)
        if not result.dominates(prior): raise PlannerCallLedgerError("planner_call_budget_regression")
        return result

    def _locked_call(self,connection,call_id):
        row=connection.execute(sql.SQL("SELECT {} FROM {} WHERE call_id=%s FOR UPDATE").format(sql.SQL(self._columns()),self._table("dynamic_planner_calls")),(call_id,)).fetchone()
        if row is None: raise PlannerCallLedgerError("planner_call_not_found")
        return self._record(row)

    @staticmethod
    def _columns():
        return "call_id,execution_id,revision_number,interaction_number,request_sha256,prompt_sha256,model_config_sha256,state,reserved_input_tokens,reserved_output_tokens,reserved_cost_microusd,response_sha256,draft_json,draft_sha256,finish_reason,input_tokens,output_tokens,actual_cost_microusd,safe_error_code,created_at,updated_at"

    @staticmethod
    def _record(r):
        return PlannerCallRecord(call_id=r[0],execution_id=r[1],revision_number=r[2],interaction_number=r[3],request_sha256=r[4],prompt_sha256=r[5],model_config_sha256=r[6],state=r[7],reserved_input_tokens=r[8],reserved_output_tokens=r[9],reserved_cost_microusd=r[10],response_sha256=r[11],draft=r[12],draft_sha256=r[13],finish_reason=r[14],input_tokens=r[15],output_tokens=r[16],actual_cost_microusd=r[17],safe_error_code=r[18],created_at=r[19],updated_at=r[20])

    @staticmethod
    def _validate_hashes(*values):
        if any(not re.fullmatch(r"[0-9a-f]{64}",value) for value in values): raise PlannerCallLedgerError("planner_call_hash_invalid")


__all__=["DynamicPlannerCallStore","PlannerCallLedgerError","PlannerCallPersistenceSettings","PlannerCallRecord"]
