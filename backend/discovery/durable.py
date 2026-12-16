"""Local synthetic Discovery only. No provider, endpoint or production dispatch."""
from dataclasses import asdict
from hashlib import sha256
import json
import re
from typing import Literal

from psycopg import sql
from pydantic import Field

from backend.planning.dynamic_completion_verification import terminal_checkpoint
from backend.planning.dynamic_mock_store import DynamicMockStateStore, ShellSnapshotV1
from backend.planning.dynamic_models import DynamicLeaseV1, DynamicLoopResultV1
from backend.planning.dynamic_state import DynamicStateError
from backend.product_facade.models import ProductContract
from backend.synthesis.response_review import inspect_envelope, ReviewError
from .receipts import EvidenceMixin
from .core import VERSION, Stop, digest, explore, need


class Turn(ProductContract):
    request: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: dict | None = None
    input_tokens: int = Field(default=0, ge=0, le=6000)
    output_tokens: int = Field(default=0, ge=0, le=800)


class Journal(ShellSnapshotV1):
    discovery_version: Literal["discovery-journal-v2"] = "discovery-journal-v2"
    turns: tuple[Turn, ...] = Field(default=(), max_length=4)


class DiscoveryStore(EvidenceMixin, DynamicMockStateStore):
    @staticmethod
    def _snapshot(payload):
        version = payload["snapshot"].get("discovery_version")
        if version != "discovery-journal-v2" and (
            version is not None or payload["snapshot"].get("checkpoint_version") != 0
        ):
            raise DynamicStateError("discovery_journal_version")
        return Journal.model_validate_json(json.dumps(payload["snapshot"]))

    def _latest_payload(self, connection, execution_id, *, lock=False):
        statement = sql.SQL(
            "SELECT agent_state, state_sha256, state_version FROM {} "
            "WHERE execution_id=%s ORDER BY sequence DESC LIMIT 1"
        ).format(self._table("checkpoints"))
        if lock:
            statement += sql.SQL(" FOR UPDATE")
        row = connection.execute(statement, (execution_id,)).fetchone()
        if not row or digest(row[0]) != row[1]:
            raise DynamicStateError("discovery_checkpoint_integrity")
        snap = self._snapshot(row[0])
        if snap.execution_id != execution_id or snap.checkpoint_version != row[2]:
            raise DynamicStateError("discovery_checkpoint_identity")
        return row[0]

    def record(self, lease, prior, turn):
        def update(current, payload):
            turns = current.turns
            if turn.decision is None:
                need(len(turns) < 4 and all(t.decision is not None for t in turns),
                     "unresolved_call")
                turns += (turn,)
            else:
                need(turns and turns[-1] == Turn(request=turn.request), "reservation")
                turns = turns[:-1] + (turn,)
            # Discovery has its own four-slot journal. Never increase the
            # three-interaction planner limit or touch the live spend ledger.
            budget = self._next_budget(
                current.budget, payload["started_ms"], int(self.clock().timestamp()*1000),
                input_tokens=len(turns)*6000, output_tokens=len(turns)*800,
            )
            return current.model_copy(update={"turns": turns, "budget": budget}), payload

        return self._mutate(lease, prior.checkpoint_version, update)


def replay(turn):
    usage = dict(prompt_tokens=turn.input_tokens, completion_tokens=turn.output_tokens,
                 total_tokens=turn.input_tokens + turn.output_tokens)
    msg = dict(role="assistant", content=json.dumps(turn.decision))
    return json.dumps(dict(model="deepseek-flash", usage=usage,
                           choices=[dict(finish_reason="stop", message=msg)])).encode()


class LocalDiscovery:
    """Construct with trusted synthetic fixtures only. Worker IDs are per run."""

    def __init__(self, store, catalog, source, mock):
        self.store, self.catalog, self.source, self.mock = store, catalog, source, mock

    def identity(self, question):
        return dict(runtime="local-discovery-v2", protocol=VERSION, scope=self.source.identity(),
                    question=digest(question), catalog=digest(asdict(self.catalog)))

    def submit(self, question, key):
        identity = self.identity(question)
        return self.store.create_shell(scope_key="discovery:" + digest(identity["scope"]),
                                       idempotency_key=key, identity=identity)

    def check(self, question, snap):
        need(digest(self.identity(question)) == snap.request_sha256, "authorization_changed")

    def _execute(self, question, snap, lease=None):
        index = 0
        # Journal writes can repeatedly win the background heartbeat CAS.
        # Cooperate at verified boundaries using the controller's current
        # version. Read-only replay must never renew an execution.
        pulse = self.store.progress_heartbeat(lease) if lease else lambda snapshot: None

        def respond(raw):
            nonlocal snap, index
            self.check(question, snap)
            pulse(snap)
            key = sha256(raw).hexdigest()
            index += 1
            if index <= len(snap.turns):
                saved = snap.turns[index-1]
                need(saved.request == key, "request_changed")
                need(saved.decision is not None, "outcome_unknown")
                return replay(saved)
            need(lease is not None, "replay_incomplete")
            snap = self.store.record(lease, snap, Turn(request=key))
            self.check(question, snap)
            pulse(snap)
            response = self.mock(raw)
            self.check(question, snap)
            try:
                envelope, decision = inspect_envelope(response)
            except ReviewError:
                raise Stop("quarantine", "invalid_response") from None
            # Store only bounded protocol choices, never free-form text.
            fields = dict(self.catalog.units)
            valid_probe = (set(decision) == {"probe", "metrics"} and
                           decision["probe"] in ("series", "split", "mix", "ratio") and
                           type(decision["metrics"]) is list and
                           1 <= len(decision["metrics"]) <= 2 and
                           all(type(x) is str and x in fields for x in decision["metrics"]))
            valid_finish = (set(decision) == {"finish", "layout", "next"} and
                            decision["layout"] in ("brief", "trend", "table") and
                            decision["next"] in ("none", "history", "segment", "denominator") and
                            type(decision["finish"]) is list and
                            1 <= len(decision["finish"]) <= 4 and
                            all(type(x) is str and len(x) == 20 and
                                all(c in "0123456789abcdef" for c in x)
                                for x in decision["finish"]))
            need(valid_probe or valid_finish or
                 (set(decision) == {"clarify"} and decision["clarify"] is True),
                 "decision_schema", "quarantine")
            usage = envelope["usage"]
            completed = Turn(request=key, decision=decision,
                             input_tokens=usage["prompt_tokens"],
                             output_tokens=usage["completion_tokens"])
            pulse(snap)
            snap = self.store.record(lease, snap, completed)
            return response

        with self.store.connection_factory() as conn:
            saved_outputs = self.store.evidence(conn, snap)

        session = self

        class CheckedSource:
            def identity(self):
                return session.source.identity()

            def read(self, name, split, catalog):
                nonlocal snap
                session.check(question, snap)
                pulse(snap)
                matrix, receipt = session.source.read(name, split, catalog)
                session.check(question, snap)
                need(type(receipt) is str and re.fullmatch(r"[0-9a-f]{64}", receipt),
                     "aggregate_receipt_invalid")
                output = dict(aggregate=receipt, matrix=digest({
                    key: [str(x) for x in values] for key, values in matrix.items()
                }))
                if index in saved_outputs:
                    need(saved_outputs[index] == output, "evidence_changed")
                else:
                    need(lease is not None, "receipt_missing")
                    pulse(snap)
                    snap = session.store.save_aggregate(lease, snap, index, output)
                return matrix, receipt

        result = explore(question, self.catalog, CheckedSource(), respond)
        self.check(question, snap)
        if result["status"] == "verified":
            need(index == len(snap.turns), "journal_length")
        pulse(snap)
        return snap, result

    def run(self, execution_id, *, question, worker_id, force_takeover=False):
        snap = self.store.snapshot(execution_id)
        self.check(question, snap)
        if snap.status != "running" or snap.lease_owner != worker_id:
            raise DynamicStateError("dynamic_stale_fence")
        lease = DynamicLeaseV1(execution_id=execution_id, worker_id=worker_id,
                               fencing_token=snap.fencing_token)
        snap, result = self._execute(question, snap, lease)
        status = {"verified": "completed", "clarify": "needs_clarification"}.get(
            result["status"], "blocked")
        # Only a result commitment is durable. Reading requires authorized
        # recomputation of all observations, receipt links and presentation.
        output = {"result_sha256": digest(result)} if status == "completed" else None
        final = self.store.finish_execution(
            lease, expected_checkpoint_version=snap.checkpoint_version,
            expected_active_revision_sha256=snap.active_revision_sha256, status=status,
            reason=result.get("reason"), final_output=output,
            now_ms=int(self.store.clock().timestamp()*1000),
        )
        return DynamicLoopResultV1(execution=final,
                                   plan_revision_hashes=(snap.active_revision_sha256,),
                                   receipt_count=len(final.completed_step_ids))

    def discovery_terminal(self, lease, question):
        # A shell completion commits a digest, never a tool output. Verify the
        # checkpoint here; read() still requires full authorized recomputation.
        with self.store.connection_factory() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            snap = terminal_checkpoint(conn, self.store, lease)
            if snap is None:
                return None
            self.check(question, snap)
            if snap.active_revision_number != 0:
                raise DynamicStateError("dynamic_completion_unknown")
            if snap.status == "completed":
                if not snap.turns or any(t.decision is None for t in snap.turns):
                    raise DynamicStateError("dynamic_completion_unknown")
                if not snap.final_output or set(snap.final_output) != {"result_sha256"}:
                    raise DynamicStateError("dynamic_completion_unknown")
            elif snap.final_output is not None:
                raise DynamicStateError("dynamic_completion_unknown")
            return snap, len(self.store.evidence(conn, snap))

    def read(self, execution_id, question):
        snap = self.store.snapshot(execution_id)
        self.check(question, snap)
        need(snap.status == "completed", "not_published")
        _, result = self._execute(question, snap)
        need(result["status"] == "verified" and
             snap.final_output == {"result_sha256": digest(result)}, "evidence_changed")
        return result
