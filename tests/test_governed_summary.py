"""Server-only synthetic gateway tests. No DB service, credentials or user uploads."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from importlib.util import find_spec
import json
from threading import Barrier, Event
from unittest import TestCase, skipUnless
from unittest.mock import patch

from backend.local_tables import governed_summary as g
from backend.local_tables.enterprise_policy import Denied, Grant, Policy, Scope


ONE = Scope("tenant-1", "department-1", "fortnight")
OTHER = replace(ONE, department="department-2")
PEER = replace(ONE, tenant="tenant-2")
OWNER = Grant("example-owner", ONE, "owner")
FIXTURE = g.engine.Fixture(672)
ROWS = FIXTURE.rows


def policy(*people):
    return Policy([OWNER, *people], b"synthetic-local-keys", 1)


def quota(n=1):
    return g.Quota(tenant_rows=n*ROWS, person_rows=n*ROWS)


class QuotaTests(TestCase):
    def test_shared_across_projects_and_departments_but_not_tenants(self):
        limit = g.Quota(tenant_rows=2*ROWS, person_rows=ROWS)
        with limit.reserve(OWNER, ROWS):
            pass
        with self.assertRaises(g.engine.Rejected), limit.reserve(
                replace(OWNER, scope=replace(OTHER, project="other")), ROWS):
            pass
        with limit.reserve(replace(OWNER, scope=PEER), ROWS):
            pass
        with limit.reserve(Grant("second", OTHER, "analyst"), ROWS):
            pass
        with self.assertRaises(g.engine.Rejected), limit.reserve(Grant("third", ONE, "owner"), 1):
            pass

    def test_running_limit_released_on_failure_but_rows_not_refunded(self):
        limit = g.Quota(tenant_rows=2*ROWS, person_rows=2*ROWS, parallelism=1)
        with self.assertRaises(TimeoutError), limit.reserve(OWNER, ROWS):
            with self.assertRaises(g.engine.Rejected), limit.reserve(OWNER, ROWS):
                pass
            raise TimeoutError
        with limit.reserve(OWNER, ROWS):
            pass
        with self.assertRaises(g.engine.Rejected), limit.reserve(OWNER, ROWS):
            pass
        for bad in (0, -1, True, 1.0, 5):
            with self.assertRaises(Denied):
                g.Quota(tenant_rows=ROWS, person_rows=ROWS, parallelism=bad)

    def test_watchdog_interrupts_cancelled_query(self):
        cancelled, interrupted = Event(), Event()

        class Query:
            interrupt = interrupted.set

        with self.assertRaisesRegex(g.engine.Rejected, "cancelled"), g._watch(Query(), cancelled):
            cancelled.set()
            self.assertTrue(interrupted.wait(2))

    def test_last_reservation_atomic(self):
        limit, barrier = quota(), Barrier(4, timeout=5)

        def attempt(i):
            barrier.wait()
            try:
                with limit.reserve(Grant(f"actor-{i}", ONE, "owner"), ROWS):
                    return 1
            except g.engine.Rejected:
                return 0

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(attempt, range(4))), 1)


@skipUnless(find_spec("duckdb"), "optional requirements-columnar.txt")
class SourceTests(TestCase):
    def test_column_projection_scope_and_signed_receipt(self):
        viewer = Grant("viewer", ONE, "executive", columns=("currency", "units"))
        other = Grant("other", OTHER, "analyst")
        peer = Grant("peer", PEER, "owner")
        gate, stats = policy(viewer, other, peer), []
        with g.sales_reports(gate, FIXTURE, quota(4), measurements=stats) as query:
            self.assertEqual(query(viewer, ONE, "report"), {"currency": "AUD", "units": 924})
            self.assertCountEqual(stats[0]["projected"], ["line_id", "units"])
            self.assertEqual(query(OWNER, ONE, "alert", fields=("currency", "sales")),
                             {"currency": "AUD", "sales": 1953119})
            self.assertCountEqual(stats[1]["projected"], ["line_id", "sales"])
            self.assertEqual(query(other, OTHER, "diagnose")["sales"], 1953119 + 924*10)
            self.assertEqual(query(peer, PEER, "report")["sales"], 1953119 + 924*100)
        self.assertEqual(len(gate.audit), 4)
        self.assertEqual(len({e["source"] for e in gate.audit}), 1)
        self.assertEqual(len({e["result_ref"] for e in gate.audit}), 4)
        self.assertTrue(all(x["matched"] == 84 and x["returnedBytes"] <= 128 for x in stats))
        for secret in ("viewer", "tenant-1", "1953119", "line_id", ".parquet"):
            self.assertNotIn(secret, json.dumps(gate.audit))
        self.assertTrue(gate.verify_audit(gate.audit, head=gate.audit_head))
        gate.audit[0]["fields"] = ["currency", "sales"]
        self.assertFalse(gate.verify_audit(gate.audit, head=gate.audit_head))

    def test_denied_does_not_open_query_connection_or_debit(self):
        limited = Grant("viewer", ONE, "executive", columns=("units", "currency"))
        admin = Grant("admin", ONE, "admin")
        fake_project = replace(OWNER, scope=replace(ONE, project="unknown"))
        gate = policy(limited, admin, fake_project)
        with g.sales_reports(gate, FIXTURE, quota()) as query:
            with patch.object(g.engine, "_open") as opened:
                for actor, scope, op, fields in (
                        (OWNER, OTHER, "report", None), (OWNER, PEER, "report", None),
                        (OWNER, ONE, "drill", None), (OWNER, ONE, "export", None),
                        (fake_project, fake_project.scope, "report", None), (admin, ONE, "report", None),
                        (limited, ONE, "diagnose", None), (limited, ONE, "report", ("currency", "sales")),
                        (replace(OWNER, version=2), ONE, "report", None),
                        (OWNER, ONE, "report", ["units"]), (OWNER, ONE, "report", ["currency"]),
                        (OWNER, ONE, "report", ["currency", "margin"]),
                        (OWNER, ONE, "report", ["currency", "sales", "sales"]),
                        (OWNER, ONE, "report", ["currency", "cost"])):
                    with self.subTest(actor=actor, op=op, fields=fields), self.assertRaises(Denied):
                        query(actor, scope, op, fields=fields)
                opened.assert_not_called()
            self.assertTrue(all(e["outcome"] == "denied" and "fields" not in e for e in gate.audit))
            self.assertEqual(query(OWNER, ONE, "report")["units"], 924)
            with self.assertRaises(Denied):
                query(OWNER, ONE, "alert")
            self.assertEqual(gate.audit[-1]["outcome"], "budget")
        with self.assertRaises(Denied):
            query(OWNER, ONE, "report")
        self.assertEqual(gate.audit[-1]["outcome"], "denied")
        self.assertTrue(gate.verify_audit(gate.audit, head=gate.audit_head))

    def test_cancel_revoke_expire_before_publication(self):
        original = g._aggregate
        for case in ("cancelled", "revoked", "expired"):
            actor = Grant("reader", ONE, "executive", until=20)
            gate, stats, cancel, now = policy(actor), [], Event(), [10]
            first, proceed = Event(), Event()

            def delay(*args):
                value = original(*args)
                first.set()
                self.assertTrue(proceed.wait(5))
                return value

            with self.subTest(case=case), g.sales_reports(
                    gate, FIXTURE, quota(), measurements=stats, clock=lambda: now[0]) as query:
                with patch.object(g, "_aggregate", delay), ThreadPoolExecutor(max_workers=1) as pool:
                    pending = pool.submit(query, actor, ONE, "report", cancelled=cancel)
                    try:
                        self.assertTrue(first.wait(5))
                        if case == "cancelled":
                            cancel.set()
                        elif case == "revoked":
                            gate.withdraw(actor)
                        else:
                            now[0] = 20
                    finally:
                        proceed.set()
                    with self.assertRaises(Denied):
                        pending.result(timeout=5)
                self.assertEqual(stats, [])
                self.assertEqual(gate.audit[-1]["outcome"], "cancelled" if case == "cancelled" else "denied")
                with self.assertRaises(Denied):
                    query(OWNER, ONE, "alert")
                self.assertEqual(gate.audit[-1]["outcome"], "budget")

    def test_empty_scope_never_becomes_zero(self):
        actor = replace(OWNER, scope=OTHER)
        gate = policy(actor)
        with g.sales_reports(gate, replace(FIXTURE, skew=True), quota()) as query:
            with self.assertRaises(Denied):
                query(actor, OTHER, "report")
        self.assertFalse(gate.audit[-1]["allowed"])
        self.assertNotIn("rows", gate.audit[-1])

    def test_engine_failure_never_leaks_source_or_retries(self):
        gate, cancelled = policy(), Event()
        cancelled.set()
        with g.sales_reports(gate, FIXTURE, quota()) as query:
            with self.assertRaises(Denied):
                query(OWNER, ONE, "report", cancelled=cancelled)
            with patch.object(g, "_aggregate", side_effect=OSError("private-value")) as run:
                with self.assertRaises(Denied) as error:
                    query(OWNER, ONE, "report")
                self.assertEqual(str(error.exception), "enterprise_denied")
                self.assertNotIn("private-value", json.dumps(gate.audit))
                run.assert_called_once()
            with self.assertRaises(Denied):
                query(OWNER, ONE, "report")
        self.assertEqual([e["outcome"] for e in gate.audit], ["cancelled", "unavailable", "budget"])
