"""Additive execution-shell adapter over the existing durable state and ledger."""
from __future__ import annotations

import json
from typing import Literal
from uuid import uuid4

from psycopg import sql
from pydantic import Field

from .checkpoint_store import canonical_json_sha256 as digest
from .dynamic_models import DynamicExecutionSnapshotV1, DynamicCumulativeBudgetV1, DynamicPlanRevisionV1
from .dynamic_postgres_store import PostgresDynamicStateStore
from .dynamic_planner_calls import DynamicPlannerCallStore, PlannerCallRecord, PlannerCallLedgerError
from .dynamic_state import DynamicStateError, dynamic_plan_revision_sha256, dynamic_steps_signature


class ShellSnapshotV1(DynamicExecutionSnapshotV1):
    snapshot_version: Literal['dynamic-execution-shell-snapshot-v1'] = 'dynamic-execution-shell-snapshot-v1'
    active_revision_number: Literal[0] = 0


class ShellCallRecordV1(PlannerCallRecord):
    record_version: Literal['dynamic-shell-call-record-v1'] = 'dynamic-shell-call-record-v1'
    revision_number: int = Field(ge=0, le=3)


class DynamicMockStateStore(PostgresDynamicStateStore):
    @staticmethod
    def _snapshot(payload):
        model = ShellSnapshotV1 if payload['snapshot']['active_revision_number'] == 0 else DynamicExecutionSnapshotV1
        return model.model_validate_json(json.dumps(payload['snapshot']))

    def create_shell(self, *, scope_key, idempotency_key, identity):
        key = self._key_hash(scope_key, idempotency_key)
        request_hash = digest(identity)
        now = self.clock()
        with self.connection_factory() as conn, conn.transaction():
            conn.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))', (f'dynamic:{scope_key}:{key}',))
            prior = conn.execute(sql.SQL('SELECT execution_id,request_sha256,plan_version FROM {} WHERE scope_key=%s AND idempotency_key_hash=%s FOR UPDATE').format(self._table('executions')), (scope_key,key)).fetchone()
            if prior:
                if prior[1] != request_hash or prior[2] != 'dynamic-mock-execution-v1':
                    raise DynamicStateError('dynamic_idempotency_conflict')
                return self._snapshot(self._latest_payload(conn, prior[0]))
            execution_id = uuid4()
            shell = {'shell_version':'dynamic-execution-shell-v1', **identity}
            shell_hash = digest(shell)
            snapshot = ShellSnapshotV1(execution_id=execution_id, request_sha256=request_hash, active_revision_sha256=shell_hash, checkpoint_version=0, fencing_token=0, status='pending', budget=DynamicCumulativeBudgetV1(), completed_step_ids=())
            payload = self._payload(snapshot, started_ms=int(now.timestamp()*1000))
            conn.execute(sql.SQL("INSERT INTO {} (execution_id,scope_key,idempotency_key_hash,request_sha256,plan_sha256,plan_version,plan_json,policy_version,runtime_version,status,state_version,checkpoint_sequence,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,'dynamic-mock-execution-v1',%s,'dynamic-mock-policy-v1','bounded-dynamic-postgres-v1','pending',0,0,%s,%s)").format(self._table('executions')), (execution_id,scope_key,key,request_hash,shell_hash,json.dumps(shell),now,now))
            conn.execute(sql.SQL('INSERT INTO {} VALUES (%s,0,%s,NULL,%s,%s)').format(self._table('dynamic_plan_revisions')), (execution_id,shell_hash,json.dumps(shell),now))
            conn.execute(sql.SQL("INSERT INTO {} VALUES (%s,0,0,'pending',%s,%s,%s)").format(self._table('checkpoints')), (execution_id,json.dumps(payload),digest(payload),now))
            return snapshot

    def shell(self, execution_id):
        with self.connection_factory() as conn:
            row=conn.execute(sql.SQL('SELECT revision_json,revision_sha256 FROM {} WHERE execution_id=%s AND revision_number=0').format(self._table('dynamic_plan_revisions')),(execution_id,)).fetchone()
        if row is None or digest(row[0]) != row[1]:
            raise DynamicStateError('dynamic_shell_integrity')
        return row[0]

    def activate_initial(self, lease, *, revision, authorized):
        with self.connection_factory() as conn, conn.transaction():
            current=self._snapshot(self._latest_payload(conn,lease.execution_id))
            row,payload,snapshot=self._guard(conn,lease,current.checkpoint_version,current.active_revision_sha256)
            if snapshot.active_revision_number != 0 or not authorized():
                raise DynamicStateError('dynamic_initial_activation_rejected')
            shell=self.shell(lease.execution_id)
            if (str(revision.project_id),revision.binding.model_dump(mode='json'),revision.normalized_sha256,revision.authorization_version) != (shell['project_id'],shell['binding'],shell['normalized_sha256'],shell['authorization_version']):
                raise DynamicStateError('dynamic_binding_mismatch')
            if revision.execution_id != lease.execution_id or revision.revision_number != 1:
                raise DynamicStateError('dynamic_revision_mismatch')
            call=conn.execute(sql.SQL("SELECT draft_json,draft_sha256 FROM {} WHERE execution_id=%s AND revision_number=0 AND state='completed'").format(self._table('dynamic_planner_calls')),(lease.execution_id,)).fetchone()
            if call is None or digest(call[0]) != call[1]:
                raise DynamicStateError('dynamic_initial_call_unverified')
            budget=self._next_budget(snapshot.budget,payload['started_ms'],int(self.clock().timestamp()*1000),plan_revisions=1,steps_accepted=len(revision.steps))
            values=snapshot.model_dump(mode='python'); values.update(snapshot_version='dynamic-execution-snapshot-v1',active_revision_number=1,active_revision_sha256=dynamic_plan_revision_sha256(revision),budget=budget)
            activated=DynamicExecutionSnapshotV1(**values)
            self._insert_revision(conn,revision,self.clock())
            self._write_checkpoint(conn,row,activated,payload,progress_signatures=(dynamic_steps_signature(revision.steps),))

    def charge_planner_interaction(self, lease, *, expected_checkpoint_version, now_ms):
        # This adapter charges only through the durable call ledger.
        with self.connection_factory() as conn:
            _,payload,snapshot=self._guard(conn,lease,expected_checkpoint_version,None)
            self._next_budget(snapshot.budget,payload['started_ms'],now_ms)
            return snapshot

    def _revisions(self, conn, execution_id):
        rows=conn.execute(sql.SQL('SELECT revision_json FROM {} WHERE execution_id=%s AND revision_number>0 ORDER BY revision_number').format(self._table('dynamic_plan_revisions')),(execution_id,)).fetchall()
        return tuple(DynamicPlanRevisionV1.model_validate_json(json.dumps(row[0])) for row in rows)

    def revision_hashes(self, execution_id):
        with self.connection_factory() as conn:
            return tuple(dynamic_plan_revision_sha256(r) for r in self._revisions(conn,execution_id))


class DynamicMockCallLedger(DynamicPlannerCallStore):
    @staticmethod
    def _record(row):
        names=DynamicPlannerCallStore._columns().split(',')
        data=dict(zip(names,row)); data['draft']=data.pop('draft_json')
        return ShellCallRecordV1(**data)

    def _guard(self,conn,lease,version):
        row=conn.execute(sql.SQL('SELECT state_version,lease_owner,lease_expires_at,lease_fencing_token FROM {} WHERE execution_id=%s FOR UPDATE').format(self._table('executions')),(lease.execution_id,)).fetchone()
        if row is None or row[1]!=lease.worker_id or row[3]!=lease.fencing_token or row[2] is None or row[2]<=self.clock():
            raise PlannerCallLedgerError('planner_call_stale_fence')
        if row[0]!=version: raise PlannerCallLedgerError('planner_call_checkpoint_conflict')
        payload=conn.execute(sql.SQL('SELECT agent_state FROM {} WHERE execution_id=%s ORDER BY sequence DESC LIMIT 1 FOR UPDATE').format(self._table('checkpoints')),(lease.execution_id,)).fetchone()[0]
        snapshot=DynamicMockStateStore._snapshot(payload)
        if snapshot.checkpoint_version!=version or snapshot.status not in {'pending','running'}:
            raise PlannerCallLedgerError('planner_call_checkpoint_invalid')
        self._live_time(row[2])
        return row,payload,snapshot

    def for_revision(self, execution_id, number):
        with self.connections() as conn:
            rows=conn.execute(sql.SQL('SELECT {} FROM {} WHERE execution_id=%s AND revision_number=%s').format(sql.SQL(self._columns()),self._table('dynamic_planner_calls')),(execution_id,number)).fetchall()
        if len(rows)>1: raise PlannerCallLedgerError('planner_call_identity_conflict')
        return self._record(rows[0]) if rows else None
