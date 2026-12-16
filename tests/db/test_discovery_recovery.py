"""Hard process exits, real lease expiry, tampering and terminal human review."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import os
import re
import subprocess
import sys
from time import sleep
import unittest
from unittest.mock import patch
from uuid import UUID

from backend.discovery.core import Catalog, Stop
from backend.discovery.durable import DiscoveryStore, LocalDiscovery
from backend.discovery.receipts import UnknownReview
from backend.planning.dynamic_models import DynamicLeaseV1
from backend.planning.dynamic_state import DynamicStateError
from scripts.evaluate_discovery import Memory
from scripts.evaluate_mix import fixture, scripted
from scripts.migrate import connect_kwargs
from tests.db import test_discovery_durable as durable


def interrupted_child(dbname, execution, point):
    if not re.fullmatch("eac_test_dynamic_worker_[a-f0-9]{32}", dbname):
        raise ValueError("disposable database required")
    h = durable.DurableDiscoveryTests("runTest")
    h.database = {**connect_kwargs(), "dbname": dbname}
    eid = UUID(execution)
    store = DiscoveryStore(h.connections, idempotency_secret=b"d"*32, lease_ttl_seconds=1)
    fields = ("events", "exposure")
    catalog = Catalog(("0", "1"), (("events", "hits"), ("exposure", "samples")),
                      (fields,), allow_mix=True, required_mix=fields)
    mock = scripted(fields, [])

    def send(raw):
        print("synthetic-dispatch", flush=True)
        if point == "sent":
            os._exit(73)
        return mock(raw)

    def intercept(method, name):
        def wrapped(*args, **kwargs):
            result = method(*args, **kwargs)
            if name == "record":
                boundary = "reserved" if result.turns[-1].decision is None else "completed"
            else:
                boundary = name
            if point == boundary:
                os._exit(73)
            return result
        return wrapped

    for name in ("record", "_insert_evidence", "save_aggregate", "finish_execution"):
        setattr(store, name, intercept(getattr(store, name), name))
    session = LocalDiscovery(store, catalog, Memory(fixture(2, 2, 0)), send)
    store.acquire_lease(eid, worker_id="child")
    session.run(eid, question="compare", worker_id="child")
    raise RuntimeError("exit not reached")


class Recovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = durable.DurableDiscoveryTests
        cls.base.setUpClass()
        cls.addClassCleanup(cls.base.doClassCleanups)

    def fresh(self):
        h = self.base("runTest")
        h.setUp()
        h.store.lease_ttl_seconds = 1
        return h

    def exercise(self, point):
        h = self.fresh()
        child = subprocess.run([sys.executable, "-m", "tests.db.test_discovery_recovery",
                                h.database_name, str(h.eid), point],
                               capture_output=True, text=True, timeout=20)
        self.assertEqual(child.returncode, 73, child.stderr[-500:])
        sent = child.stdout.splitlines().count("synthetic-dispatch")
        snap = h.store.snapshot(h.eid)
        if point == "finish_execution":
            self.assertEqual(snap.status, "completed")
            self.assertEqual(sent, 4)
            self.assertEqual(h.controller.read(h.eid, "compare")["status"], "verified")
            self.assertEqual(len(h.store.list_receipts(h.eid)), 2)
            self.assertEqual(h.sizes, [])
            return
        self.assertEqual(snap.lease_owner, "child")
        self.assertEqual(len(h.store.list_receipts(h.eid)), int(point == "save_aggregate"))
        old = DynamicLeaseV1(execution_id=h.eid, worker_id="child", fencing_token=snap.fencing_token)
        with h.connections() as conn:
            expiry = conn.execute("SELECT lease_expires_at FROM agent_runtime.executions "
                                  "WHERE execution_id=%s", (h.eid,)).fetchone()[0]
        self.assertLess(datetime.now(UTC), expiry)
        with self.assertRaisesRegex(DynamicStateError, "dynamic_lease_unavailable"):
            h.store.acquire_lease(h.eid, worker_id="other", force_takeover=True)
        sleep(max(0, (expiry - datetime.now(UTC)).total_seconds()))
        outcome = h.execute()
        latest = h.store.snapshot(h.eid)
        self.assertGreater(latest.fencing_token, old.fencing_token)
        with self.assertRaisesRegex(DynamicStateError, "dynamic_stale_fence"):
            h.store.renew_lease(old, expected_checkpoint_version=latest.checkpoint_version)
        if point in ("sent", "reserved"):
            self.assertEqual(sent, int(point == "sent"))
            self.assertEqual(outcome.outcome, "blocked")
            self.assertEqual(latest.stop_reason, "outcome_unknown")
            self.assertEqual(h.sizes, [])
            self.assertEqual(latest.budget.input_tokens, 6000)
        else:
            self.assertEqual(outcome.outcome, "completed", outcome)
            self.assertEqual(sent + len(h.sizes), 4)
            self.assertEqual(latest.budget.input_tokens, 24000)
            self.assertEqual(latest.budget.tool_executions, 2)
            self.assertEqual(outcome.receipt_count, 2)
            self.assertEqual(h.controller.read(h.eid, "compare")["status"], "verified")
            self.assertEqual(sent + len(h.sizes), 4)

    def test_process_boundaries(self):
        for point in ("reserved", "sent", "completed", "_insert_evidence",
                      "save_aggregate", "finish_execution"):
            for repeat in range(3):
                with self.subTest(point=point, repeat=repeat):
                    self.exercise(point)

    def published(self):
        h = self.fresh()
        outcome = h.execute()
        snap = h.store.snapshot(h.eid)
        diagnostics = (outcome.outcome, outcome.safe_error_code, outcome.heartbeat_count,
                       outcome.checkpoint_version, outcome.receipt_count, snap.status)
        self.assertEqual(outcome.receipt_count, 2, diagnostics)
        self.assertEqual(outcome.outcome, "completed", diagnostics)
        self.assertEqual(snap.status, "completed", diagnostics)
        self.assertEqual(h.controller.read(h.eid, "compare")["status"], "verified")
        return h

    def test_receipts_alone_do_not_publish_after_interrupted_finish(self):
        h = self.fresh()
        with patch.object(h.store, "finish_execution", side_effect=RuntimeError("before terminal")):
            outcome = h.execute()
        self.assertEqual(outcome.receipt_count, 2)
        self.assertEqual(outcome.outcome, "failed")
        self.assertEqual(outcome.safe_error_code, "dynamic_worker_operation_failed")
        self.assertNotEqual(h.store.snapshot(h.eid).status, "completed")
        with self.assertRaisesRegex(Stop, "not_published"):
            h.controller.read(h.eid, "compare")

    def test_independent_receipt_integrity(self):
        # The foreign receipt and unmodified control must remain readable.
        second = self.published()
        control = self.published()
        for change in ("delete", "corrupt", "move", "extra"):
            with self.subTest(change=change):
                # A prior subtest failure must never leak its execution into the next case.
                h = self.published()
                with h.connections() as conn:
                    if change == "delete":
                        conn.execute("DELETE FROM agent_runtime.step_receipts "
                                     "WHERE execution_id=%s AND step_id='aggregate_1'", (h.eid,))
                    elif change == "corrupt":
                        conn.execute("UPDATE agent_runtime.step_receipts SET output_sha256=%s "
                                     "WHERE execution_id=%s", ("0"*64, h.eid))
                    elif change == "move":
                        conn.execute("UPDATE agent_runtime.step_receipts SET idempotency_token="
                                     "(SELECT idempotency_token FROM agent_runtime.step_receipts "
                                     "WHERE execution_id=%s AND step_id='aggregate_1') "
                                     "WHERE execution_id=%s AND step_id='aggregate_1'", (second.eid, h.eid))
                    else:
                        conn.execute("INSERT INTO agent_runtime.step_receipts "
                                     "(execution_id,step_id,action_name,idempotency_token,input_sha256,"
                                     "status,started_at) VALUES (%s,'extra','bad',%s,%s,'started',now())",
                                     (h.eid, "b"*64, "c"*64))
                    conn.commit()
                    with self.assertRaisesRegex(DynamicStateError, "discovery_receipt_invalid"):
                        h.controller.read(h.eid, "compare")
        for item in (second, control):
            self.assertEqual(item.controller.read(item.eid, "compare")["status"], "verified")

    def test_old_identity_does_not_create_a_fresh_budget(self):
        h = self.fresh()
        identity = h.controller.identity("compare")
        identity["runtime"] = "local-discovery-v1"
        from backend.discovery.core import digest
        key = "prior-runtime"
        old = h.store.create_shell(scope_key="discovery:" + digest(identity["scope"]),
                                   idempotency_key=key, identity=identity)
        with self.assertRaisesRegex(DynamicStateError, "dynamic_idempotency_conflict"):
            h.controller.submit("compare", key)
        self.assertEqual(h.store.snapshot(old.execution_id).checkpoint_version, 0)

    def test_review_revoked_after_insert_rolls_back(self):
        h = self.fresh()
        def timeout(raw):
            raise TimeoutError()
        h.controller.mock = timeout
        self.assertEqual(h.execute().outcome, "blocked")
        grants = iter([True, True, True, True, False])
        reviewer = UnknownReview(h.store, actor="operator", can_review=lambda *_: next(grants),
                                 evidence_for=lambda *_: "e"*64)
        ticket = reviewer.ticket(h.eid)
        with self.assertRaisesRegex(DynamicStateError, "review_denied"):
            reviewer.resolve(h.eid, ticket, "confirmed_succeeded", "e"*64)
        with h.connections() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM agent_runtime.reconciliation_events "
                                          "WHERE execution_id=%s", (h.eid,)).fetchone(), (0,))
        reviewer.can_review = lambda a, eid: eid == h.eid and a == "operator"
        self.assertEqual(reviewer.resolve(h.eid, ticket, "confirmed_succeeded", "e"*64),
                         "confirmed_succeeded")
        self.assertEqual(h.store.snapshot(h.eid).status, "blocked")
        with self.assertRaises(Stop):
            h.controller.read(h.eid, "compare")

    def test_unknown_review(self):
        h = self.fresh()
        def timeout(raw):
            h.sizes.append(len(raw))
            raise TimeoutError()
        h.controller.mock = timeout
        self.assertEqual(h.execute().outcome, "blocked")
        before = h.store.snapshot(h.eid)
        proofs = {}
        reviewer = UnknownReview(h.store, actor="reviewer",
                                 can_review=lambda a,e: a == "reviewer" and e == h.eid,
                                 evidence_for=lambda e,t,d: proofs.get((e,t,d)))
        ticket = reviewer.ticket(h.eid)
        with self.assertRaisesRegex(DynamicStateError, "review_denied"):
            reviewer.ticket(self.fresh().eid)
        decision = "confirmed_failed"
        evidence = "d"*64
        with self.assertRaisesRegex(DynamicStateError, "review_missing_evidence"):
            reviewer.resolve(h.eid, ticket, decision, evidence)
        proofs[h.eid,ticket,decision] = evidence
        with self.assertRaisesRegex(DynamicStateError, "review_ticket_changed"):
            reviewer.resolve(h.eid, "0"*64, decision, evidence)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: reviewer.resolve(h.eid,ticket,decision,evidence), range(2)))
        self.assertEqual(results, [decision]*2)
        proofs[h.eid,ticket,"confirmed_succeeded"] = "e"*64
        with self.assertRaisesRegex(DynamicStateError, "review_conflict"):
            reviewer.resolve(h.eid, ticket, "confirmed_succeeded", "e"*64)
        with h.connections() as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM agent_runtime.reconciliation_events "
                                          "WHERE execution_id=%s", (h.eid,)).fetchone(), (1,))
        self.assertNotEqual(h.execute().outcome, "completed")
        self.assertEqual(h.store.snapshot(h.eid), before)
        with self.assertRaises(Stop):
            h.controller.read(h.eid, "compare")
        self.assertEqual(len(h.sizes), 1)


if __name__ == "__main__":
    interrupted_child(*sys.argv[1:])
