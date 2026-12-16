"""Independent synthetic aggregate evidence and terminal unknown-call review."""
import hmac
import json
import re
from uuid import uuid4

from psycopg import sql

from backend.planning.dynamic_state import DynamicStateError
from .core import digest


def require(ok, code="discovery_receipt_invalid"):
    if not ok:
        raise DynamicStateError(code)


def binding(snap, index):
    turn = snap.turns[index-1]
    return digest(["discovery-receipt-v2", str(snap.execution_id), snap.request_sha256,
                   snap.active_revision_sha256, index, turn.request, turn.decision])


class EvidenceMixin:
    """The caller owns the execution row lock for every write."""

    def _insert_evidence(self, conn, snap, index, output):
        unknown = output is None
        name = f"unknown_{index}" if unknown else f"aggregate_{index}"
        action = "discovery.unknown" if unknown else "discovery.aggregate"
        identity = binding(snap, index)
        token = self._key_hash(name, digest([identity, output]))
        now = self.clock()
        conn.execute(sql.SQL(
            "INSERT INTO {} (execution_id,step_id,action_name,idempotency_token,input_sha256,"
            "status,output_json,output_sha256,error_code,started_at,finished_at) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)"
        ).format(self._table("step_receipts")), (
            snap.execution_id, name, action, token, identity,
            "ambiguous" if unknown else "succeeded", None if unknown else json.dumps(output),
            None if unknown else digest(output), "outcome_unknown" if unknown else None, now, now,
        ))
        return name

    def evidence(self, conn, snap, *, lock=False):
        query = sql.SQL(
            "SELECT step_id,action_name,idempotency_token,input_sha256,status,output_json,"
            "output_sha256,error_code FROM {} WHERE execution_id=%s ORDER BY step_id"
        ).format(self._table("step_receipts"))
        if lock:
            query += sql.SQL(" FOR UPDATE")
        rows = conn.execute(query, (snap.execution_id,)).fetchall()
        unknown = snap.status == "blocked" and snap.stop_reason == "outcome_unknown"
        expected = list(snap.completed_step_ids)
        if snap.status == "completed":
            probes = [f"aggregate_{i}" for i, t in enumerate(snap.turns, 1)
                      if (t.decision or {}).get("probe") in ("series", "split")]
            require(expected == probes and bool(probes))
        if unknown:
            require(snap.turns and snap.turns[-1].decision is None)
            expected.append(f"unknown_{len(snap.turns)}")
        require([r[0] for r in rows] == expected)
        outputs = {}
        for name, action, token, identity, state, output, checksum, error in rows:
            require(re.fullmatch(r"(aggregate|unknown)_[1-4]", name))
            index = int(name[-1])
            require(index <= len(snap.turns) and identity == binding(snap, index))
            require(hmac.compare_digest(token, self._key_hash(name, digest([identity, output]))))
            if name.startswith("unknown_"):
                require(unknown and action == "discovery.unknown" and state == "ambiguous"
                        and output is checksum is None and error == "outcome_unknown")
            else:
                require(action == "discovery.aggregate" and state == "succeeded" and error is None
                        and type(output) is dict and set(output) == {"aggregate", "matrix"}
                        and digest(output) == checksum)
                outputs[index] = output
        return outputs

    def save_aggregate(self, lease, snap, index, output):
        with self.connection_factory() as conn, conn.transaction():
            row, payload, current = self._guard(conn, lease, snap.checkpoint_version,
                                                snap.active_revision_sha256)
            require(current == snap and index == len(current.turns))
            self.evidence(conn, current, lock=True)
            name = self._insert_evidence(conn, current, index, output)
            budget = self._next_budget(
                current.budget, payload["started_ms"], int(self.clock().timestamp()*1000),
                tool_attempts=current.budget.tool_attempts + 1,
                tool_executions=current.budget.tool_executions + 1,
            )
            updated = current.model_copy(update=dict(
                completed_step_ids=current.completed_step_ids+(name,), budget=budget))
            self._write_checkpoint(conn, row, updated, payload)
            return updated.model_copy(update={"checkpoint_version": row[1]+1})

    def _write_checkpoint(self, connection, row, snapshot, payload, **kwargs):
        if kwargs.get("terminal"):
            if snapshot.status == "blocked" and snapshot.stop_reason == "outcome_unknown":
                self._insert_evidence(connection, snapshot, len(snapshot.turns), None)
            self.evidence(connection, snapshot, lock=True)
        super()._write_checkpoint(connection, row, snapshot, payload, **kwargs)


class UnknownReview:
    """Trusted operator context only. Decisions never resume execution or release spend."""

    def __init__(self, store, *, actor, can_review, evidence_for):
        self.store, self.actor = store, actor
        self.can_review, self.evidence_for = can_review, evidence_for

    def _authorize(self, eid):
        require(re.fullmatch("[a-z][a-z0-9_-]{0,127}", self.actor) and
                self.can_review(self.actor, eid) is True, "discovery_review_denied")

    def _ticket(self, conn, eid):
        self._authorize(eid)
        row = conn.execute(sql.SQL(
            "SELECT status,state_version,lease_owner,lease_expires_at,lease_fencing_token,"
            "request_sha256 FROM {} WHERE execution_id=%s FOR UPDATE"
        ).format(self.store._table("executions")), (eid,)).fetchone()
        require(row and row[0] == "failed" and row[2] is row[3] is None, "review_unavailable")
        snap = self.store._snapshot(self.store._latest_payload(conn, eid, lock=True))
        require(snap.status == "blocked" and snap.stop_reason == "outcome_unknown"
                and snap.final_output is None and snap.lease_owner is None
                and (snap.checkpoint_version, snap.fencing_token, snap.request_sha256)
                == (row[1], row[4], row[5]), "review_unavailable")
        self.store.evidence(conn, snap, lock=True)
        self._authorize(eid)
        return f"unknown_{len(snap.turns)}", digest([
            "unknown-review-v1", self.actor, snap.model_dump(mode="json")])

    def ticket(self, eid):
        with self.store.connection_factory() as conn, conn.transaction():
            return self._ticket(conn, eid)[1]

    def resolve(self, eid, ticket, decision, evidence_sha256):
        require(decision in ("confirmed_failed", "confirmed_succeeded") and
                re.fullmatch("[0-9a-f]{64}", evidence_sha256), "review_invalid")
        with self.store.connection_factory() as conn, conn.transaction():
            step, current = self._ticket(conn, eid)
            require(ticket == current, "review_ticket_changed")
            require(self.evidence_for(eid, current, decision) == evidence_sha256,
                    "review_missing_evidence")
            table = self.store._table("reconciliation_events")
            conn.execute(sql.SQL(
                "INSERT INTO {} (event_id,execution_id,step_id,decision,evidence_sha256,"
                "actor_id,created_at) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                "ON CONFLICT (execution_id,step_id) DO NOTHING"
            ).format(table), (uuid4(), eid, step, decision, evidence_sha256,
                             self.actor, self.store.clock()))
            saved = conn.execute(sql.SQL(
                "SELECT decision,evidence_sha256,actor_id FROM {} "
                "WHERE execution_id=%s AND step_id=%s FOR SHARE"
            ).format(table), (eid, step)).fetchone()
            require(saved == (decision, evidence_sha256, self.actor), "review_conflict")
            self._authorize(eid)
            return saved[0]
