"""Synthetic logical storage tests. PG17 locking and runtime grants need real integration.

The SQLite adapter exercises the actual document queries, constraints, compare
and swap and failure rollback in memory. It cannot prove PostgreSQL isolation.
"""

import json
import sqlite3
from unittest import TestCase
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from backend.local_tables import enterprise_vault as vault
from backend.local_tables.enterprise_policy import Denied, Grant, Policy, Scope


SECRET = b"unit-test-synthetic-secret"
BINDING = "a" * 64
OTHER = "b" * 64
FIRST = {"records": [{"version": 1, "amount": 62300, "label": "模拟复盘"}], "active": True}
SECOND = {"records": [{"version": 1, "amount": 62300, "label": "模拟复盘"}], "active": False}


class Memory:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("CREATE TABLE project_owners (project_id uuid, owner_user_id uuid,"
                        " PRIMARY KEY(project_id, owner_user_id))")
        self.db.create_function("jsonb_typeof", 1,
                                lambda v: "object" if type(json.loads(v)) is dict else "other")
        vault.provision(self)

    def execute(self, sql, params=()):
        if sql.startswith("REVOKE"):
            return
        translated = (sql.replace("product_facade.", "").replace("product_auth.", "")
                      .replace(" FOR UPDATE", "").replace("%s", "?"))
        values = [json.dumps(v.obj) if isinstance(v, Jsonb) else v for v in params]
        cur = self.db.execute(translated, values)
        if sql.strip().startswith("SELECT version, data "):
            cur.row_factory = lambda c, row: (row[0], json.loads(row[1]))
        return cur

    def owner(self):
        ids = (uuid4(), uuid4())
        self.db.execute("INSERT INTO project_owners VALUES (?,?)", tuple(map(str, ids)))
        return ids


class EnterpriseVaultTests(TestCase):
    def setUp(self):
        self.conn = Memory()
        self.db = self.conn.db
        self.addCleanup(self.db.close)
        self.ids = self.conn.owner()
        self.other = self.conn.owner()
        self.db.commit()

    def call(self, f, *args, now=100, ids=None, binding=BINDING, key=SECRET):
        with self.db:
            return f(self.conn, self.ids if ids is None else ids, binding, now, *args, secret=key)

    def lose(self):
        with self.db:
            self.db.execute("DELETE FROM enterprise_vault WHERE project_id=?", (str(self.ids[0]),))

    def test_edit_reopen_cas_and_ttl_anchored_at_initial_write(self):
        self.assertEqual(self.call(vault.load), vault.EMPTY)
        self.assertEqual(self.call(vault.save, "", None), ("", 0))
        with self.assertRaises(Denied):
            self.call(vault.backup)
        version, expires = self.call(vault.save, "", FIRST)
        self.assertEqual(expires, 3700)
        self.assertEqual(self.call(vault.save, version, FIRST, now=200), (version, expires))
        new, same = self.call(vault.save, version, SECOND, now=201)
        self.assertNotEqual(new, version)
        self.assertEqual(same, expires)
        for stale in (None, "", "unknown", version):
            with self.assertRaises(Denied):
                self.call(vault.save, stale, None, now=202)
        resumed = self.call(vault.load, now=3699, ids=tuple(map(str, self.ids)))
        self.assertEqual(resumed, (new, same, SECOND))
        self.assertEqual(self.call(vault.load, now=3700), vault.EMPTY)
        self.assertEqual(self.db.execute("SELECT count(*) FROM enterprise_vault").fetchone(), (0,))
        self.assertEqual(self.db.execute("SELECT expires,seal FROM enterprise_head").fetchone(), (0, ""))
        fresh, later = self.call(vault.save, "", FIRST, now=3800)
        self.assertNotIn(fresh, {new, version})
        self.assertEqual(later, 7400)

    def test_recovery_only_after_loss_and_only_for_latest_authorized_snapshot(self):
        first, _ = self.call(vault.save, "", FIRST)
        obsolete = self.call(vault.backup)
        current, expires = self.call(vault.save, first, SECOND, now=110)
        blob = self.call(vault.backup, now=120)
        self.assertNotIn(SECRET, blob)
        self.assertNotIn(str(self.ids[0]).encode(), blob)
        self.call(vault.save, "", SECOND, ids=self.other)
        peer = self.call(vault.backup, ids=self.other)
        with self.assertRaises(Denied):
            self.call(vault.restore, blob)
        self.lose()
        for f, args in ((vault.load, ()), (vault.backup, ()), (vault.save, (current, FIRST)),
                        (vault.save, ("", FIRST))):
            with self.assertRaises(Denied):
                self.call(f, *args)
        for invalid in (peer, obsolete, blob.replace(b"62300", b"72300"), blob + b" ",
                        b"[]", b"[null,{}]", b"x", b"\xff", None, b"[" * 4000):
            with self.assertRaises(Denied):
                self.call(vault.restore, invalid)
        for kwargs in ({"now": expires}, {"now": 99}, {"binding": OTHER}, {"key": b"x" * 40}):
            with self.assertRaises(Denied):
                self.call(vault.restore, blob, **kwargs)
        expected = current, expires, SECOND
        self.assertEqual(self.call(vault.restore, blob, now=3699), expected)
        self.assertEqual(self.call(vault.load, now=3699), expected)
        with self.assertRaises(Denied):
            self.call(vault.restore, blob, now=3699)

    def test_retirement_by_delete_revoked_binding_expiration_and_owner_cascade(self):
        for cause in ("delete", "revoked", "expired", "owner"):
            ids = self.conn.owner()
            version, expires = self.call(vault.save, "", FIRST, ids=ids)
            blob = self.call(vault.backup, ids=ids)
            if cause == "delete":
                self.assertEqual(self.call(vault.save, version, None, ids=ids), ("", 0))
            elif cause == "revoked":
                self.assertEqual(self.call(vault.load, ids=ids, binding=OTHER), vault.EMPTY)
            elif cause == "expired":
                self.assertEqual(self.call(vault.load, ids=ids, now=expires), vault.EMPTY)
            else:
                with self.db:
                    self.db.execute("DELETE FROM project_owners WHERE project_id=?", (str(ids[0]),))
            self.assertEqual(self.call(vault.load, ids=ids), vault.EMPTY)
            with self.assertRaises(Denied):
                self.call(vault.restore, blob, ids=ids)
        self.assertEqual(self.db.execute("SELECT count(*) FROM enterprise_head").fetchone(), (3,))

    def test_tampered_or_lost_head_never_permits_recovery(self):
        for edit in ("UPDATE enterprise_head SET expires=4000", "UPDATE enterprise_head SET seal=''",
                     "UPDATE enterprise_head SET binding='unauthorized'",
                     "UPDATE enterprise_head SET signature='invalid'", "DELETE FROM enterprise_head"):
            ids = self.conn.owner()
            self.call(vault.save, "", FIRST, ids=ids)
            blob = self.call(vault.backup, ids=ids)
            with self.db:
                self.db.execute(edit + " WHERE project_id=?", (str(ids[0]),))
            with self.assertRaises(Denied):
                self.call(vault.load, ids=ids)
            with self.db:
                self.db.execute("DELETE FROM enterprise_vault WHERE project_id=?", (str(ids[0]),))
            with self.assertRaises(Denied):
                self.call(vault.restore, blob, ids=ids)

    def test_payload_tamper_and_replay_fail_closed_no_implicit_repair(self):
        first, _ = self.call(vault.save, "", FIRST)
        latest, _ = self.call(vault.save, first, SECOND)
        blob = self.call(vault.backup)
        for revision in (first, latest):
            with self.db:
                self.db.execute("UPDATE enterprise_vault SET version=?,data=?", (revision, json.dumps(FIRST)))
            for f, args in ((vault.load, ()), (vault.save, (latest, FIRST)), (vault.restore, (blob,))):
                with self.assertRaises(Denied):
                    self.call(f, *args)

    def test_conflict_between_head_and_document_write_rolls_back(self):
        first, expires = self.call(vault.save, "", FIRST)
        self.db.execute("CREATE TRIGGER refuse_update BEFORE UPDATE ON enterprise_vault "
                        "BEGIN SELECT RAISE(IGNORE); END;")
        with self.assertRaises(Denied):
            self.call(vault.save, first, SECOND, now=200)
        self.assertEqual(self.call(vault.load), (first, expires, FIRST))

    def test_restored_rule_remains_verifiable_and_cannot_resurrect_after_revocation(self):
        scope = Scope(BINDING, "department", "synthetic")
        actors = [Grant(role, scope, role) for role in ("analyst", "finance", "owner")]
        analyst, reviewer, owner = actors
        gate = Policy(actors, SECRET, 100)
        day = "2026-01-01"
        draft = gate.submit(analyst, scope, version=1, rules={"basis": "line"}, source=OTHER, effective=day)
        reviewed = gate.review(reviewer, scope, draft, source=OTHER)
        issued = gate.approve(owner, scope, reviewed, source=OTHER)
        saved = dict(record=issued, events=gate.audit, head=gate.audit_head)
        version, expires = self.call(vault.save, "", saved)
        blob = self.call(vault.backup)
        self.lose()
        self.assertEqual(self.call(vault.restore, blob, now=111), (version, expires, saved))
        data = self.call(vault.load, now=112)[2]
        later = Policy(actors, SECRET, 112, audit_head=data["head"])
        self.assertTrue(later.verify_audit(data["events"], head=data["head"]))
        self.assertEqual(later.use(analyst, scope, data["record"], source=OTHER, as_of=day),
                         {"basis": "line"})
        data["record"] = later.revoke(owner, scope, data["record"])
        data["events"].extend(later.audit)
        data["head"] = later.audit_head
        self.call(vault.save, version, data, now=112)
        latest = self.call(vault.backup, now=112)
        self.lose()
        with self.assertRaises(Denied):
            self.call(vault.restore, blob, now=113)
        restored = self.call(vault.restore, latest, now=114)[2]
        after = Policy(actors, SECRET, 114, audit_head=restored["head"])
        self.assertTrue(after.verify_audit(restored["events"], head=restored["head"]))
        with self.assertRaises(Denied):
            after.use(analyst, scope, restored["record"], source=OTHER, as_of=day)

    def test_secret_metadata_and_json_constraints(self):
        for invalid in ({"a": 1.1}, [], {1: "bad"}, {"a": ("tuple",)}, {"s": "\x00"},
                        {"s": "\ud800"}, {"a": float("nan")}, {"too large": "x" * 2097152}):
            with self.assertRaises(Denied):
                self.call(vault.save, "", invalid)
        for kwargs in ({"ids": (UUID(int=0), "bad-id")}, {"now": True}, {"now": -1},
                       {"key": None}, {"key": b"short"}, {"binding": OTHER.upper()}):
            with self.assertRaises(Denied):
                self.call(vault.load, **kwargs)
        self.assertEqual(self.call(vault.load), vault.EMPTY)
