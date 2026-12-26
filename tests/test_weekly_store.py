"""Offline document checks. Actual locking and permissions need the PG17 rehearsal."""

from pathlib import Path
from tempfile import gettempdir
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
from uuid import uuid4

from fastapi import HTTPException

from backend.local_tables import weekly_store as store
from backend.product_facade.studio_profile import HOME, TABLE_HOME


class WeeklyStoreTests(TestCase):
    def setUp(self):
        self.conn = Mock()
        self.conn.execute.return_value.rowcount = 1
        self.profile = SimpleNamespace(signing=uuid4().hex)
        self.ids = (uuid4(), uuid4())

    def test_no_schema_or_connections_for_ordinary_studio(self):
        temp = Path(gettempdir()).resolve()
        for root in (HOME, TABLE_HOME, temp / "eac-studio-p1-12345678",
                     temp / "other" / "eac-studio-tables-12345678"):
            store.provision(self.conn, root)
            self.profile.root = root
            with self.assertRaises(HTTPException) as denied:
                store.transact(self.profile, None, None, None, None, binding=None, csrf=None)
            self.assertEqual(denied.exception.status_code, 403)
        self.conn.execute.assert_not_called()
        self.assertTrue(store.disposable(temp / "eac-studio-tables-12345678"))

    def save(self, current, expected, change, now=100):
        return store._save(self.conn, self.profile, self.ids, "binding", current, expected, change, now)

    def test_replay_and_revision_do_not_renew_or_mutate_history(self):
        saved = self.save(store.EMPTY, "", lambda old: {"entries": ["one"]})
        self.assertEqual(saved[1], 100 + 28 * 86400)
        self.assertEqual(self.save(saved, saved[0], lambda old: old, now=200), saved)
        self.assertEqual(self.conn.execute.call_count, 1)

        def add(old):
            old["entries"].append("two")
            return old

        updated = self.save(saved, saved[0], add, now=300)
        self.assertNotEqual(updated[0], saved[0])
        self.assertEqual(updated[1], saved[1])
        self.assertEqual(saved[2]["entries"], ["one"])
        self.assertEqual(updated[2]["entries"], ["one", "two"])
        self.assertEqual(self.save(updated, updated[0], lambda old: None), store.EMPTY)

    def test_stale_or_missing_version_cannot_apply_mutations(self):
        current = ("current", 400, {"entries": []})
        change = Mock()
        for expected in (None, "older", ""):
            with self.assertRaises(HTTPException) as stale:
                self.save(current, expected, change)
            self.assertEqual(stale.exception.status_code, 409)
        self.assertEqual(self.save(current, None, None), current)
        change.assert_not_called()
        self.conn.execute.assert_not_called()

    def test_update_requires_one_row_for_the_expected_owner_scope_and_version(self):
        self.conn.execute.return_value.rowcount = 0
        with self.assertRaises(HTTPException) as stale:
            self.save(("first", 400, {"entries": []}), "first", lambda old: {"entries": [1]})
        self.assertEqual(stale.exception.status_code, 409)
        self.assertEqual(self.conn.execute.call_args.args[1][-4:], (*self.ids, "binding", "first"))

    def test_signature_covers_scope_version_expiry_and_contents(self):
        def seal(binding="a", version="v1", expires=100, entries=None):
            return store._sign(self.profile, binding, version, expires, entries or {"a": 1, "b": 2})

        self.assertEqual(seal(), seal(entries={"b": 2, "a": 1}))
        self.assertEqual(5, len({seal(), seal(binding="b"), seal(version="v2"),
                                 seal(expires=101), seal(entries={"a": 2, "b": 1})}))
