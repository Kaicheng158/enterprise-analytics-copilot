"""PostgreSQL persistence adapter for the bounded dynamic-planning contracts.

It reuses agent_runtime executions, checkpoints and step_receipts.  Migration
012 adds only immutable Plan revisions, verified observations and a fencing
counter.  The adapter is local/default-off and has no HTTP or provider entry.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import hmac
import json
import re
import logging
from time import monotonic
from typing import Any, Callable
from uuid import UUID

import psycopg
from psycopg import sql

from .checkpoint_models import PersistentStepReceipt
from .checkpoint_store import canonical_json_sha256
from .dynamic_models import (
    DynamicCumulativeBudgetV1,
    DynamicExecutionSnapshotV1,
    DynamicLeaseV1,
    DynamicPlanRevisionV1,
    DynamicPlanningLimitsV1,
    VerifiedDynamicObservationV1,
)
from .dynamic_state import DynamicStateError, dynamic_plan_revision_sha256, dynamic_steps_signature


ConnectionFactory = Callable[[], AbstractContextManager[psycopg.Connection]]
Clock = Callable[[], datetime]


class PostgresDynamicStateStore:
    """Transactional dynamic state on the existing Durable Runtime tables."""

    def __init__(
        self,
        connection_factory: ConnectionFactory,
        *,
        schema: str = "agent_runtime",
        idempotency_secret: bytes,
        clock: Clock | None = None,
        lease_ttl_seconds: int = 30,
        limits: DynamicPlanningLimitsV1 | None = None,
    ):
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
            raise ValueError("invalid dynamic runtime schema")
        if len(idempotency_secret) < 32:
            raise ValueError("dynamic idempotency secret must be at least 32 bytes")
        if not 1 <= lease_ttl_seconds <= 300:
            raise ValueError("invalid dynamic lease TTL")
        self.connection_factory = connection_factory
        self.schema = schema
        self.secret = bytes(idempotency_secret)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.lease_ttl_seconds = lease_ttl_seconds
        self.limits = limits or DynamicPlanningLimitsV1()

    def _table(self, name: str):
        return sql.Identifier(self.schema, name)

    def _key_hash(self, scope: str, key: str) -> str:
        if not scope or not key or len(scope) > 160 or len(key) > 200:
            raise ValueError("invalid dynamic idempotency input")
        return hmac.new(self.secret, f"{scope}\0{key}".encode(), sha256).hexdigest()

    @staticmethod
    def _db_status(status: str) -> str:
        return "completed" if status == "completed" else "failed" if status in {"blocked", "needs_clarification"} else status

    @staticmethod
    def _payload(snapshot, *, started_ms, in_flight=(), progress_signatures=()):
        return {
            "dynamic_runtime_version": "bounded-dynamic-postgres-v1",
            "snapshot": snapshot.model_dump(mode="json"),
            "started_ms": started_ms,
            "in_flight": list(in_flight),
            "progress_signatures": list(progress_signatures),
        }

    @staticmethod
    def _snapshot(payload) -> DynamicExecutionSnapshotV1:
        return DynamicExecutionSnapshotV1.model_validate_json(
            json.dumps(payload["snapshot"], ensure_ascii=False, sort_keys=True)
        )

    def _latest_payload(self, connection, execution_id, *, lock=False):
        suffix = sql.SQL(" FOR UPDATE") if lock else sql.SQL("")
        row = connection.execute(
            sql.SQL("SELECT agent_state FROM {} WHERE execution_id=%s ORDER BY sequence DESC LIMIT 1").format(self._table("checkpoints")) + suffix,
            (execution_id,),
        ).fetchone()
        if row is None:
            raise DynamicStateError("dynamic_execution_not_found")
        return row[0]

    def find_idempotent(self, *, scope_key, idempotency_key, request_sha256):
        key_hash = self._key_hash(scope_key, idempotency_key)
        with self.connection_factory() as connection:
            row = connection.execute(
                sql.SQL("SELECT execution_id,request_sha256,plan_version FROM {} WHERE scope_key=%s AND idempotency_key_hash=%s").format(self._table("executions")),
                (scope_key, key_hash),
            ).fetchone()
            if row is None:
                return None
            if row[1] != request_sha256 or row[2] != "dynamic-dataset-plan-revision-v1":
                raise DynamicStateError("dynamic_idempotency_conflict")
            return self._snapshot(self._latest_payload(connection, row[0]))

    def create(self, *, scope_key, idempotency_key, request_sha256, initial_revision, now_ms):
        key_hash = self._key_hash(scope_key, idempotency_key)
        revision_hash = dynamic_plan_revision_sha256(initial_revision)
        budget = DynamicCumulativeBudgetV1(planner_interactions=1, plan_revisions=1, steps_accepted=len(initial_revision.steps))
        self._assert_budget(budget)
        now = self.clock()
        snapshot = DynamicExecutionSnapshotV1(
            execution_id=initial_revision.execution_id, request_sha256=request_sha256,
            active_revision_number=1, active_revision_sha256=revision_hash,
            checkpoint_version=0, fencing_token=0, status="pending", budget=budget,
            completed_step_ids=(),
        )
        payload = self._payload(snapshot, started_ms=now_ms, progress_signatures=(dynamic_steps_signature(initial_revision.steps),))
        with self.connection_factory() as connection:
            with connection.transaction():
                connection.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"dynamic:{scope_key}:{key_hash}",),
                )
                row = connection.execute(
                    sql.SQL("SELECT execution_id,request_sha256,plan_version FROM {} WHERE scope_key=%s AND idempotency_key_hash=%s FOR UPDATE").format(self._table("executions")),
                    (scope_key, key_hash),
                ).fetchone()
                if row is not None:
                    if row[1] != request_sha256 or row[2] != "dynamic-dataset-plan-revision-v1":
                        raise DynamicStateError("dynamic_idempotency_conflict")
                    return self._snapshot(self._latest_payload(connection, row[0]))
                connection.execute(
                    sql.SQL("""INSERT INTO {} (execution_id,scope_key,idempotency_key_hash,request_sha256,
                        plan_sha256,plan_version,plan_json,policy_version,runtime_version,status,
                        state_version,checkpoint_sequence,created_at,updated_at,lease_fencing_token)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending',0,0,%s,%s,0)""").format(self._table("executions")),
                    (initial_revision.execution_id, scope_key, key_hash, request_sha256, revision_hash,
                     "dynamic-dataset-plan-revision-v1", json.dumps(initial_revision.model_dump(mode="json")),
                     "bounded-dynamic-planning-policy-v1", "bounded-dynamic-postgres-v1", now, now),
                )
                self._insert_revision(connection, initial_revision, now)
                connection.execute(
                    sql.SQL("INSERT INTO {} (execution_id,sequence,state_version,execution_status,agent_state,state_sha256,created_at) VALUES (%s,0,0,'pending',%s,%s,%s)").format(self._table("checkpoints")),
                    (initial_revision.execution_id, json.dumps(payload), canonical_json_sha256(payload), now),
                )
        return snapshot

    def acquire_lease(self, execution_id, *, worker_id, force_takeover=False):
        with self.connection_factory() as connection:
            with connection.transaction():
                row = connection.execute(
                    sql.SQL("SELECT status,lease_owner,lease_expires_at,lease_fencing_token,state_version FROM {} WHERE execution_id=%s FOR UPDATE").format(self._table("executions")),
                    (execution_id,),
                ).fetchone()
                if row is None: raise DynamicStateError("dynamic_execution_not_found")
                payload = self._latest_payload(connection, execution_id, lock=True); snapshot = self._snapshot(payload)
                if snapshot.checkpoint_version != row[4]:
                    raise DynamicStateError("dynamic_checkpoint_inconsistent")
                if snapshot.status in {"completed","blocked","needs_clarification"}: raise DynamicStateError("dynamic_execution_terminal")
                now = self.clock()
                expires = now + timedelta(seconds=self.lease_ttl_seconds)
                owner, lease_expires, fence = row[1], row[2], row[3]
                if owner == worker_id and lease_expires and lease_expires > now:
                    return DynamicLeaseV1(execution_id=execution_id, worker_id=worker_id, fencing_token=fence)
                if owner is not None and lease_expires and lease_expires > now:
                    raise DynamicStateError("dynamic_lease_unavailable")
                fence += 1
                version = snapshot.checkpoint_version + 1
                running = snapshot.model_copy(
                    update={
                        "status": "running",
                        "checkpoint_version": version,
                        "lease_owner": worker_id,
                        "fencing_token": fence,
                    }
                )
                state = self._payload(
                    running,
                    started_ms=payload["started_ms"],
                    in_flight=payload.get("in_flight", ()),
                    progress_signatures=payload.get("progress_signatures", ()),
                )
                connection.execute(
                    sql.SQL("UPDATE {} SET status='running',state_version=%s,checkpoint_sequence=%s,lease_owner=%s,lease_expires_at=%s,lease_fencing_token=%s,updated_at=%s WHERE execution_id=%s").format(self._table("executions")),
                    (version, version, worker_id, expires, fence, now, execution_id),
                )
                connection.execute(
                    sql.SQL("INSERT INTO {} (execution_id,sequence,state_version,execution_status,agent_state,state_sha256,created_at) VALUES (%s,%s,%s,'running',%s,%s,%s)").format(self._table("checkpoints")),
                    (execution_id, version, version, json.dumps(state), canonical_json_sha256(state), now),
                )
                self._live_time(expires)
        return DynamicLeaseV1(execution_id=execution_id, worker_id=worker_id, fencing_token=fence)

    def progress_heartbeat(self, lease):
        """Per-run cooperative renewal. A blocked call still needs the Worker."""
        last = self.clock()
        interval = timedelta(seconds=self.lease_ttl_seconds / 3)

        def pulse(snapshot):
            nonlocal last
            now = self.clock()
            if now < last:
                raise DynamicStateError("dynamic_clock_invalid")
            if now - last >= interval:
                # A concurrent checkpoint, takeover or expiry must fail closed.
                self.renew_lease(lease, expected_checkpoint_version=snapshot.checkpoint_version)
                last = now

        return pulse

    def renew_lease(
        self,
        lease: DynamicLeaseV1,
        *,
        expected_checkpoint_version: int,
    ) -> DynamicLeaseV1:
        """Extend one current lease without changing durable execution state.

        Heartbeats are deliberately not Checkpoints: they cannot advance CAS,
        change the fencing token, reset cumulative budgets or revive a terminal
        execution.  A caller that lost owner/fence/version/expiry receives a
        content-free error and is no longer authorized to publish a result.
        """

        started = monotonic()
        with self.connection_factory() as connection:
            with connection.transaction():
                querying = monotonic()
                row = connection.execute(
                    sql.SQL(
                        "SELECT status,state_version,lease_owner,lease_expires_at,"
                        "lease_fencing_token FROM {} WHERE execution_id=%s FOR UPDATE"
                    ).format(self._table("executions")),
                    (lease.execution_id,),
                ).fetchone()
                if row is None:
                    raise DynamicStateError("dynamic_execution_not_found")
                self._check_execution(row, lease, expected_checkpoint_version,
                                      started, querying, "renew")
                payload = self._latest_payload(connection, lease.execution_id, lock=True)
                snapshot = self._snapshot(payload)
                if snapshot.checkpoint_version != row[1]:
                    raise DynamicStateError("dynamic_checkpoint_inconsistent")
                if snapshot.status in {"completed", "blocked", "needs_clarification"}:
                    raise DynamicStateError("dynamic_execution_terminal")
                now = self._check_execution(row, lease, expected_checkpoint_version,
                                            started, querying, "publish_renewal")
                expires = now + timedelta(seconds=self.lease_ttl_seconds)
                cursor = connection.execute(
                    sql.SQL(
                        "UPDATE {} SET lease_expires_at=%s,updated_at=%s "
                        "WHERE execution_id=%s AND state_version=%s AND lease_owner=%s "
                        "AND lease_fencing_token=%s AND lease_expires_at>%s"
                    ).format(self._table("executions")),
                    (
                        expires,
                        now,
                        lease.execution_id,
                        expected_checkpoint_version,
                        lease.worker_id,
                        lease.fencing_token,
                        now,
                    ),
                )
                if cursor.rowcount != 1:
                    raise DynamicStateError("dynamic_stale_fence")
                self._live_time(row[3])
        return lease

    def release_lease(self, lease):
        with self.connection_factory() as connection:
            with connection.transaction():
                row = connection.execute(
                    sql.SQL("SELECT status,state_version,lease_owner,lease_expires_at,lease_fencing_token FROM {} WHERE execution_id=%s FOR UPDATE").format(self._table("executions")),
                    (lease.execution_id,),
                ).fetchone()
                if row is None or row[2] != lease.worker_id or row[4] != lease.fencing_token:
                    raise DynamicStateError("dynamic_stale_fence")
                payload = self._latest_payload(connection, lease.execution_id, lock=True)
                snapshot = self._snapshot(payload)
                now = self._live_time(row[3])
                if snapshot.checkpoint_version != row[1]:
                    raise DynamicStateError("dynamic_checkpoint_inconsistent")
                version = row[1] + 1
                released = snapshot.model_copy(update={"checkpoint_version":version,"lease_owner":None,"fencing_token":row[4]})
                state = self._payload(released,started_ms=payload["started_ms"],in_flight=payload.get("in_flight",()),progress_signatures=payload.get("progress_signatures",()))
                cursor = connection.execute(sql.SQL(
                    "UPDATE {} SET state_version=%s,checkpoint_sequence=%s,lease_owner=NULL,"
                    "lease_expires_at=NULL,updated_at=%s WHERE execution_id=%s AND state_version=%s "
                    "AND lease_owner=%s AND lease_fencing_token=%s AND lease_expires_at>%s"
                ).format(self._table("executions")), (version, version, now, lease.execution_id,
                                                     row[1], lease.worker_id, lease.fencing_token, now))
                if cursor.rowcount != 1:
                    raise DynamicStateError("dynamic_stale_fence")
                connection.execute(sql.SQL("INSERT INTO {} (execution_id,sequence,state_version,execution_status,agent_state,state_sha256,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)").format(self._table("checkpoints")),(lease.execution_id,version,version,self._db_status(released.status),json.dumps(state),canonical_json_sha256(state),now))
                self._live_time(row[3])

    def snapshot(self, execution_id):
        with self.connection_factory() as connection:
            return self._snapshot(self._latest_payload(connection, execution_id))

    def active_revision(self, execution_id):
        with self.connection_factory() as connection:
            row = connection.execute(sql.SQL("SELECT revision_json FROM {} WHERE execution_id=%s ORDER BY revision_number DESC LIMIT 1").format(self._table("dynamic_plan_revisions")), (execution_id,)).fetchone()
        if row is None: raise DynamicStateError("dynamic_execution_not_found")
        return DynamicPlanRevisionV1.model_validate_json(
            json.dumps(row[0], ensure_ascii=False, sort_keys=True)
        )

    def revision_hashes(self, execution_id):
        with self.connection_factory() as connection:
            return tuple(row[0] for row in connection.execute(sql.SQL("SELECT revision_sha256 FROM {} WHERE execution_id=%s ORDER BY revision_number").format(self._table("dynamic_plan_revisions")), (execution_id,)).fetchall())

    def list_receipts(self, execution_id):
        snapshot = self.snapshot(execution_id)
        receipts = {item.step_id: item for item in self._all_receipts(execution_id)}
        return tuple(receipts[item] for item in snapshot.completed_step_ids if item in receipts)

    def _all_receipts(self, execution_id):
        with self.connection_factory() as connection:
            rows = connection.execute(sql.SQL("SELECT execution_id,step_id,action_name,idempotency_token,input_sha256,status,output_json,output_sha256,tool_call_id,error_code,started_at,finished_at FROM {} WHERE execution_id=%s ORDER BY started_at,step_id").format(self._table("step_receipts")), (execution_id,)).fetchall()
        return tuple(PersistentStepReceipt(execution_id=r[0],step_id=r[1],action_name=r[2],idempotency_token=r[3],input_sha256=r[4],status=r[5],output=r[6],output_sha256=r[7],tool_call_id=r[8],error_code=r[9],started_at=r[10],finished_at=r[11]) for r in rows)

    def receipt(self, execution_id, step_id):
        return next((item for item in self._all_receipts(execution_id) if item.step_id == step_id), None)

    def charge_planner_interaction(self, lease, *, expected_checkpoint_version, now_ms):
        def mutate(snapshot, payload):
            budget = self._next_budget(snapshot.budget, payload["started_ms"], now_ms, planner_interactions=snapshot.budget.planner_interactions + 1)
            return snapshot.model_copy(update={"budget": budget}), payload
        return self._mutate(lease, expected_checkpoint_version, mutate)

    def start_step(self, lease, *, active_revision_sha256, expected_checkpoint_version, step_id, now_ms, action_name=None, input_payload=None, idempotency_token=None):
        if not action_name or input_payload is None or not idempotency_token:
            raise DynamicStateError("dynamic_step_identity_missing")
        input_sha256 = canonical_json_sha256(input_payload)
        with self.connection_factory() as connection:
            with connection.transaction():
                row, payload, snapshot = self._guard(connection, lease, expected_checkpoint_version, active_revision_sha256)
                prior = connection.execute(sql.SQL("SELECT status FROM {} WHERE execution_id=%s AND step_id=%s FOR UPDATE").format(self._table("step_receipts")), (lease.execution_id,step_id)).fetchone()
                if prior:
                    if prior[0] == "succeeded": return snapshot, False
                    raise DynamicStateError("dynamic_outcome_ambiguous")
                budget = self._next_budget(snapshot.budget,payload["started_ms"],now_ms,tool_attempts=snapshot.budget.tool_attempts+1)
                in_flight = tuple(payload.get("in_flight",())) + (step_id,)
                next_snapshot = snapshot.model_copy(update={"budget":budget})
                self._write_checkpoint(connection,row,next_snapshot,payload,in_flight=in_flight)
                now=self.clock()
                connection.execute(sql.SQL("INSERT INTO {} (execution_id,step_id,action_name,idempotency_token,input_sha256,status,started_at) VALUES (%s,%s,%s,%s,%s,'started',%s)").format(self._table("step_receipts")), (lease.execution_id,step_id,action_name,idempotency_token,input_sha256,now))
                self._live_time(row[3])
                return next_snapshot.model_copy(update={"checkpoint_version":expected_checkpoint_version+1,"lease_owner":lease.worker_id,"fencing_token":lease.fencing_token}), True

    def finish_step(self, lease, *, active_revision_sha256, expected_checkpoint_version, receipt, now_ms):
        if receipt.execution_id != lease.execution_id:
            raise DynamicStateError("dynamic_receipt_scope_mismatch")
        if receipt.status != "succeeded" or receipt.output is None or canonical_json_sha256(receipt.output) != receipt.output_sha256:
            raise DynamicStateError("dynamic_receipt_integrity_invalid")
        with self.connection_factory() as connection:
            with connection.transaction():
                row,payload,snapshot=self._guard(connection,lease,expected_checkpoint_version,active_revision_sha256)
                prior=connection.execute(sql.SQL("SELECT status,action_name,idempotency_token,input_sha256 FROM {} WHERE execution_id=%s AND step_id=%s FOR UPDATE").format(self._table("step_receipts")),(lease.execution_id,receipt.step_id)).fetchone()
                if prior is None or prior[0] != "started" or receipt.step_id not in payload.get("in_flight",[]): raise DynamicStateError("dynamic_step_not_started")
                if (prior[1],prior[2],prior[3]) != (receipt.action_name,receipt.idempotency_token,receipt.input_sha256):
                    raise DynamicStateError("dynamic_receipt_identity_mismatch")
                budget=self._next_budget(snapshot.budget,payload["started_ms"],now_ms,tool_executions=snapshot.budget.tool_executions+1)
                completed=snapshot.completed_step_ids+(receipt.step_id,)
                next_snapshot=snapshot.model_copy(update={"budget":budget,"completed_step_ids":completed})
                self._write_checkpoint(connection,row,next_snapshot,payload,in_flight=tuple(x for x in payload.get("in_flight",[]) if x!=receipt.step_id))
                connection.execute(sql.SQL("UPDATE {} SET action_name=%s,idempotency_token=%s,input_sha256=%s,status='succeeded',output_json=%s,output_sha256=%s,tool_call_id=%s,finished_at=%s WHERE execution_id=%s AND step_id=%s").format(self._table("step_receipts")),(receipt.action_name,receipt.idempotency_token,receipt.input_sha256,json.dumps(receipt.output),receipt.output_sha256,receipt.tool_call_id,receipt.finished_at,lease.execution_id,receipt.step_id))
                self._live_time(row[3])
                return next_snapshot.model_copy(update={"checkpoint_version":expected_checkpoint_version+1,"lease_owner":lease.worker_id,"fencing_token":lease.fencing_token})

    def save_observation(self, lease, *, expected_checkpoint_version, observation):
        digest=canonical_json_sha256(observation.model_dump(mode="json"))
        with self.connection_factory() as connection:
            with connection.transaction():
                execution,_,snapshot = self._guard(connection,lease,expected_checkpoint_version,observation.active_revision_sha256)
                if (
                    observation.execution_id != lease.execution_id
                    or observation.completed_step_ids != snapshot.completed_step_ids
                ):
                    raise DynamicStateError("dynamic_observation_scope_mismatch")
                row=connection.execute(
                    sql.SQL("SELECT observation_sha256 FROM {} WHERE execution_id=%s AND revision_number=(SELECT max(revision_number) FROM {} WHERE execution_id=%s) FOR UPDATE").format(
                        self._table("dynamic_observations"), self._table("dynamic_plan_revisions")
                    ),
                    (lease.execution_id,lease.execution_id),
                ).fetchone()
                if row:
                    if row[0]!=digest: raise DynamicStateError("dynamic_observation_conflict")
                    return
                revision=self._active_revision(connection,lease.execution_id)
                now = self._live_time(execution[3])
                connection.execute(sql.SQL("INSERT INTO {} (execution_id,revision_number,observation_sha256,observation_json,created_at) VALUES (%s,%s,%s,%s,%s)").format(self._table("dynamic_observations")),(lease.execution_id,revision.revision_number,digest,json.dumps(observation.model_dump(mode="json")),now))
                self._live_time(execution[3])

    def activate_revision(self, lease, *, expected_checkpoint_version, expected_active_revision_sha256, revision, now_ms):
        with self.connection_factory() as connection:
            with connection.transaction():
                row,payload,snapshot=self._guard(connection,lease,expected_checkpoint_version,expected_active_revision_sha256)
                active=self._active_revision(connection,lease.execution_id)
                if payload.get("in_flight"): raise DynamicStateError("dynamic_step_in_flight")
                if (revision.execution_id!=lease.execution_id or revision.plan_id!=active.plan_id or revision.project_id!=active.project_id or revision.binding!=active.binding or revision.normalized_sha256!=active.normalized_sha256 or revision.authorization_version!=active.authorization_version or revision.revision_number!=active.revision_number+1 or revision.parent_revision_sha256!=expected_active_revision_sha256): raise DynamicStateError("dynamic_revision_mismatch")
                old={s.step_id for rev in self._revisions(connection,lease.execution_id) for s in rev.steps}
                if old.intersection(s.step_id for s in revision.steps): raise DynamicStateError("dynamic_step_identity_reused")
                signature=dynamic_steps_signature(revision.steps)
                if signature in payload.get("progress_signatures",[]): raise DynamicStateError("dynamic_no_progress_loop")
                budget=self._next_budget(snapshot.budget,payload["started_ms"],now_ms,replans=snapshot.budget.replans+1,plan_revisions=snapshot.budget.plan_revisions+1,steps_accepted=snapshot.budget.steps_accepted+len(revision.steps))
                self._insert_revision(connection,revision,self.clock())
                next_snapshot=snapshot.model_copy(update={"active_revision_number":revision.revision_number,"active_revision_sha256":dynamic_plan_revision_sha256(revision),"budget":budget})
                self._write_checkpoint(connection,row,next_snapshot,payload,progress_signatures=tuple(payload.get("progress_signatures",()))+(signature,))
                return next_snapshot.model_copy(update={"checkpoint_version":expected_checkpoint_version+1,"lease_owner":lease.worker_id,"fencing_token":lease.fencing_token})

    def fail_execution(self, lease, *, expected_checkpoint_version, expected_active_revision_sha256, reason, now_ms):
        return self._terminal(lease,expected_checkpoint_version,expected_active_revision_sha256,"blocked",reason,None,now_ms)

    def finish_execution(self, lease, *, expected_checkpoint_version, expected_active_revision_sha256, status, reason, final_output, now_ms):
        return self._terminal(lease,expected_checkpoint_version,expected_active_revision_sha256,status,reason,final_output,now_ms)

    def _terminal(self,lease,version,active_hash,status,reason,output,now_ms):
        with self.connection_factory() as connection:
            with connection.transaction():
                row,payload,snapshot=self._guard(connection,lease,version,active_hash)
                if payload.get("in_flight") and status=="completed": raise DynamicStateError("dynamic_step_in_flight")
                budget=self._next_budget(snapshot.budget,payload["started_ms"],now_ms)
                next_snapshot=snapshot.model_copy(update={"status":status,"stop_reason":reason,"final_output":output,"budget":budget,"lease_owner":None})
                self._write_checkpoint(connection,row,next_snapshot,payload,in_flight=(),terminal=True)
                return next_snapshot.model_copy(update={"checkpoint_version":version+1,"fencing_token":lease.fencing_token})

    def _mutate(self,lease,version,fn):
        with self.connection_factory() as connection:
            with connection.transaction():
                row,payload,snapshot=self._guard(connection,lease,version,None)
                next_snapshot,payload=fn(snapshot,payload)
                self._write_checkpoint(connection,row,next_snapshot,payload)
                return next_snapshot.model_copy(update={"checkpoint_version":version+1,"lease_owner":lease.worker_id,"fencing_token":lease.fencing_token})

    def _check_execution(self, row, lease, version, started, querying, phase):
        now = self.clock()
        owner_changed = row[2] != lease.worker_id
        fence_changed = row[4] != lease.fencing_token
        remaining = None if row[3] is None else (row[3] - now).total_seconds() * 1000
        stale = owner_changed or fence_changed or remaining is None or remaining <= 0
        conflict = row[1] != version
        logger = logging.getLogger(__name__)
        logger.log(logging.INFO if stale or conflict else logging.DEBUG,
                   "phase=%s setup_ms=%.2f elapsed_ms=%.2f remaining_ms=%s "
                   "owner_changed=%s fence_changed=%s version_delta=%d",
                   phase, (querying - started) * 1000, (monotonic() - started) * 1000,
                   remaining, owner_changed, fence_changed, row[1] - version)
        if stale:
            raise DynamicStateError("dynamic_stale_fence")
        if conflict:
            raise DynamicStateError("dynamic_checkpoint_conflict")
        return now

    def _live_time(self, expires):
        # The execution row stays locked. Time, unlike owner and fence, can
        # change during any later SQL statement. Raise inside the transaction.
        now = self.clock()
        if expires is None or now >= expires:
            logging.getLogger(__name__).info(
                "phase=transaction_expiry remaining_ms=%s",
                None if expires is None else (expires - now).total_seconds() * 1000,
            )
            raise DynamicStateError("dynamic_stale_fence")
        return now

    def _guard(self,connection,lease,version,active_hash):
        querying = monotonic()
        row=connection.execute(sql.SQL("SELECT status,state_version,lease_owner,lease_expires_at,lease_fencing_token FROM {} WHERE execution_id=%s FOR UPDATE").format(self._table("executions")),(lease.execution_id,)).fetchone()
        if row is None: raise DynamicStateError("dynamic_execution_not_found")
        self._check_execution(row, lease, version, querying, querying, "guard")
        payload=self._latest_payload(connection,lease.execution_id,lock=True); snapshot=self._snapshot(payload)
        self._live_time(row[3])
        if snapshot.checkpoint_version != version:
            raise DynamicStateError("dynamic_checkpoint_inconsistent")
        if snapshot.status in {"completed","blocked","needs_clarification"}: raise DynamicStateError("dynamic_execution_terminal")
        if active_hash is not None and snapshot.active_revision_sha256!=active_hash: raise DynamicStateError("dynamic_inactive_plan")
        return row,payload,snapshot

    def _write_checkpoint(self,connection,row,snapshot,payload,*,in_flight=None,progress_signatures=None,terminal=False):
        version=row[1]+1
        updated=snapshot.model_copy(update={"checkpoint_version":version,"lease_owner":None if terminal else row[2],"fencing_token":row[4]})
        state=self._payload(updated,started_ms=payload["started_ms"],in_flight=payload.get("in_flight",()) if in_flight is None else in_flight,progress_signatures=payload.get("progress_signatures",()) if progress_signatures is None else progress_signatures)
        now = self._live_time(row[3])
        cursor = connection.execute(sql.SQL(
            "UPDATE {} SET status=%s,state_version=%s,checkpoint_sequence=%s,"
            "lease_owner=CASE WHEN %s THEN NULL ELSE lease_owner END,"
            "lease_expires_at=CASE WHEN %s THEN NULL ELSE lease_expires_at END,updated_at=%s "
            "WHERE execution_id=%s AND state_version=%s AND lease_owner=%s "
            "AND lease_fencing_token=%s AND lease_expires_at>%s"
        ).format(self._table("executions")), (
            self._db_status(updated.status), version, version, terminal, terminal, now,
            updated.execution_id, row[1], row[2], row[4], now,
        ))
        if cursor.rowcount!=1: raise DynamicStateError("dynamic_checkpoint_conflict")
        connection.execute(sql.SQL("INSERT INTO {} (execution_id,sequence,state_version,execution_status,agent_state,state_sha256,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)").format(self._table("checkpoints")),(updated.execution_id,version,version,self._db_status(updated.status),json.dumps(state),canonical_json_sha256(state),now))
        self._live_time(row[3])

    def _next_budget(self,budget,started_ms,now_ms,**updates):
        if now_ms < started_ms:
            raise DynamicStateError("dynamic_clock_invalid")
        elapsed=max(budget.elapsed_ms,now_ms-started_ms)
        if elapsed>self.limits.max_elapsed_ms: raise DynamicStateError("dynamic_time_limit")
        values=budget.model_dump(mode="python"); values.update(updates); values["elapsed_ms"]=elapsed
        checks=(("planner_interactions",self.limits.max_planner_interactions,"dynamic_planner_limit"),("replans",self.limits.max_replans,"dynamic_replan_limit"),("plan_revisions",self.limits.max_plan_revisions,"dynamic_revision_limit"),("steps_accepted",self.limits.max_steps_accepted,"dynamic_step_limit"),("tool_attempts",self.limits.max_tool_attempts,"dynamic_tool_attempt_limit"),("tool_executions",self.limits.max_tool_executions,"dynamic_tool_execution_limit"))
        for name,maximum,code in checks:
            if values[name]>maximum: raise DynamicStateError(code)
        next_budget=DynamicCumulativeBudgetV1(**values)
        if not next_budget.dominates(budget): raise DynamicStateError("dynamic_budget_regression")
        return next_budget

    def _assert_budget(self,budget):
        self._next_budget(DynamicCumulativeBudgetV1(),0,budget.elapsed_ms,**{k:v for k,v in budget.model_dump().items() if k not in {"budget_version","elapsed_ms"}})

    def _insert_revision(self,connection,revision,now):
        connection.execute(sql.SQL("INSERT INTO {} (execution_id,revision_number,revision_sha256,parent_revision_sha256,revision_json,created_at) VALUES (%s,%s,%s,%s,%s,%s)").format(self._table("dynamic_plan_revisions")),(revision.execution_id,revision.revision_number,dynamic_plan_revision_sha256(revision),revision.parent_revision_sha256,json.dumps(revision.model_dump(mode="json")),now))

    def _active_revision(self,connection,execution_id):
        row=connection.execute(sql.SQL("SELECT revision_json FROM {} WHERE execution_id=%s ORDER BY revision_number DESC LIMIT 1").format(self._table("dynamic_plan_revisions")),(execution_id,)).fetchone()
        if row is None: raise DynamicStateError("dynamic_execution_not_found")
        return DynamicPlanRevisionV1.model_validate_json(
            json.dumps(row[0], ensure_ascii=False, sort_keys=True)
        )

    def _revisions(self,connection,execution_id):
        return tuple(
            DynamicPlanRevisionV1.model_validate_json(
                json.dumps(r[0], ensure_ascii=False, sort_keys=True)
            )
            for r in connection.execute(
                sql.SQL("SELECT revision_json FROM {} WHERE execution_id=%s ORDER BY revision_number").format(self._table("dynamic_plan_revisions")),
                (execution_id,),
            ).fetchall()
        )


__all__ = ["PostgresDynamicStateStore"]
