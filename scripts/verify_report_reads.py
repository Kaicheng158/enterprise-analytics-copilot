"""W1 real PG checks. Never attach to an existing Studio or use its credentials."""
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest
from unittest.mock import patch, PropertyMock
from uuid import UUID

import psycopg

from scripts.studio_restart_checks import fresh, Session, state
from scripts.verify_history import create, project
from scripts.verify_monthly_brief import local_server
from scripts.verify_regions import counts, data
from scripts.verify_views import snapshot


class ReportReadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = cls.enterClassContext(fresh())

    def test_checkout_starts_fresh(self):
        db = self.db
        with db.report_read():
            with db.connections() as first:
                pid = first.info.backend_pid
                first.autocommit = True
                first.execute("SET application_name = 'synthetic'")
                first.execute("SELECT pg_advisory_lock(117)")
                first.execute("CREATE TEMP TABLE transient_marker(id integer)")
                first.autocommit = False
                first.execute("UPDATE product_facade.studio_sessions SET version=0 WHERE false")
            with db.connections() as reused:
                self.assertEqual(reused.info.backend_pid, pid)
                self.assertFalse(reused.autocommit)
                self.assertEqual(reused.info.transaction_status, psycopg.pq.TransactionStatus.IDLE)
                self.assertEqual(reused.execute("""SELECT current_setting('application_name')='synthetic',
                    to_regclass('pg_temp.transient_marker'),pg_advisory_unlock(117)""").fetchone(),
                    (False, None, False))
        self.assertTrue(first.closed)

    def test_nested_and_concurrent_fences_stay_separate(self):
        db = self.db
        def peer():
            with db.report_read(), db.connections() as other:
                return other.execute("SELECT pg_try_advisory_xact_lock(118)").fetchone()[0]

        with db.report_read(), db.connections() as outer, outer.transaction():
            outer.execute("SELECT pg_advisory_xact_lock(118)")
            with db.connections() as inner:
                self.assertIsNot(inner, outer)
                self.assertFalse(inner.execute("SELECT pg_try_advisory_xact_lock(118)").fetchone()[0])
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertFalse(pool.submit(peer).result(timeout=5))
            self.assertEqual(outer.info.transaction_status, psycopg.pq.TransactionStatus.INTRANS)
        self.assertTrue(outer.closed and inner.closed)
        self.assertTrue(peer())

    def test_failed_checkout_never_returns_to_slot(self):
        db = self.db
        with db.report_read():
            with self.assertRaises(psycopg.errors.DivisionByZero), db.connections() as bad:
                bad.execute("SELECT 1/0")
            self.assertTrue(bad.closed)
            with db.connections() as good:
                self.assertEqual(good.execute("SELECT 1").fetchone(), (1,))
            with patch.object(type(db), "binding", new_callable=PropertyMock, return_value="x"):
                with self.assertRaises(ValueError), db.connections():
                    self.fail("accepted a mismatched instance")
            self.assertTrue(good.closed)
        with db.connections() as ordinary:
            self.assertFalse(ordinary.closed)
        self.assertTrue(ordinary.closed)

    def test_owner_receipt_and_revocation_are_live(self):
        db = self.db
        # Keep the fixture TestCase out of unittest module discovery.
        from scripts.studio_restart_checks import Fixtures
        app = state.application(db)
        with local_server(SimpleNamespace(app=app), 8836):
            owner = Session(Fixtures)
            other = Session(Fixtures, "other@example.com")
            pid = project(owner, "Report checks")
            url = owner.upload(pid, data["sample"](0), "csv")
            parent = create(owner, url, "销售额环比")
            report = url+"/"+parent
            regions = report+"/regions"
            uid = create(owner, regions, data["CASES"][0][0])
            child = regions+"/"+uid
            counts(db, 2)
            before = snapshot(db)
            for path in (report, child):
                other.call(path, expected=(404,))
                self.assertEqual(owner.call(path)["status"], "completed")
            self.assertEqual(snapshot(db), before)
            with db.connections() as conn, conn.transaction():
                self.assertEqual(conn.execute("""UPDATE agent_runtime.step_receipts SET input_sha256=%s
                    WHERE execution_id=%s AND action_name='aggregate_dataset_revision'""",
                    ("0"*64, parent)).rowcount, 1)
            for path in (report, child):
                owner.call(path, expected=(404, 409))
            principal = app.state.auth_service.require_principal(owner.cookie.split("=", 1)[1])[0]
            app.state.product_dataset_service._authorization.revoke_project(principal, UUID(pid))
            for path in (report, child):
                owner.call(path, expected=(404,))
            counts(db, 2)
