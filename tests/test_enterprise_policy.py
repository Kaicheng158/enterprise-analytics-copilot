"""Synthetic UAT-13 policy-level acceptance. No user accounts, mail or models.

Freeze the operation-to-identity expectations from docs/uat-enterprise.md
independently of implementation constants. Each matrix cell gets a new policy
and a fresh signed draft. Additional adversarial variants never pad denominators.
"""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import asdict, replace
from hashlib import sha256
import json
from threading import Barrier
from unittest import TestCase

from backend.local_tables.enterprise_policy import Denied, Grant, Policy, Scope


OPS = ("diagnose", "report", "drill", "export", "alert",
       "submit", "approve", "act", "members", "audit")
EXPECTED = (
    {1, 2, 6}, {1, 2, 3, 4, 5, 7, 8}, {2}, {9}, {10}, set(), set(), set(), set()
)
MONEY = ("row_id", "product", "currency", "settled", "sales", "refund",
         "recovered_cost", "variable_cost")
SECRET = b"synthetic-policy-unit-test"
SOURCE = sha256(b"synthetic-v1").hexdigest()
RULE = {"refund": "settled", "days": 45}
DATE = "2026-01-05"


class Fixture:
    def __init__(self, tenant="one"):
        other = "two" if tenant == "one" else "one"
        self.s = Scope(tenant, "east", "same-project")
        self.west = replace(self.s, department="west")
        self.peer = replace(self.s, tenant=other)
        self.author = Grant("creator", self.s, "analyst")
        self.boss = Grant("director", self.s, "owner", version=2)
        self.finance = Grant("reviewer", self.s, "finance")
        self.admin = Grant("sysadmin", self.s, "admin")
        self.auditor = Grant("internal", self.s, "auditor")
        self.manager = Grant("overview", self.s, "executive")
        self.dual = Grant("multiple", self.west, "owner")
        self.dual_other = Grant("multiple", self.peer, "analyst")
        self.people = [
            self.author, self.boss, self.manager, self.admin, self.auditor,
            Grant("other", self.west, "analyst"), Grant("other-boss", self.peer, "owner"),
            self.dual, replace(self.boss, version=1),
        ]
        self.members = [*self.people[:-1], self.finance, self.dual_other]
        self.sales = 1000 if tenant == "one" else 2000
        self.rows = [
            dict(**asdict(scope), product="same-sku", row_id=f"masked-{i}", currency="AUD",
                 settled=DATE, units=2, sales=amount, refund=100,
                 recovered_cost=10, variable_cost=500, contact="forbidden", payment="private")
            for scope, amount in ((self.s, self.sales), (self.west, 99971), (self.peer, 99972))
            for i in range(3)
        ]

    def gate(self, *extra, now=100, remove=()):
        return Policy([g for g in self.members + list(extra) if g not in remove], SECRET, now)

    def submit(self, gate, actor=None, version=1, rules=None):
        return gate.submit(actor or self.author, self.s, source=SOURCE, version=version,
                           effective=DATE, rules=RULE if rules is None else rules)

    def reviewed(self, gate, *, version=1):
        return gate.review(self.finance, self.s, self.submit(gate, version=version), source=SOURCE)

    def issue(self, gate):
        return gate.approve(self.boss, self.s, self.reviewed(gate), source=SOURCE)


class EnterprisePolicyTests(TestCase):
    def dispatch(self, f, gate, actor, op, reviewed):
        if op in ("diagnose", "report", "drill", "export", "alert"):
            return gate.read(actor, f.s, op, f.rows)
        if op == "submit":
            return f.submit(gate, actor, version=2)
        if op == "approve":
            return gate.approve(actor, f.s, reviewed, source=SOURCE)
        if op == "members":
            replacement = Grant("new-analyst", f.s, "analyst")
            gate.member_change(actor, f.s, replacement)
            return replacement
        gate.require(actor, f.s, op)
        if op == "audit":
            return deepcopy(gate.audit)
        self.assertEqual(op, "act")
        return {"action": "review-in-7-days"}

    def test_uat_13_two_tenants_nine_actors_ten_effects(self):
        allowed = denied = 0
        for tenant in ("one", "two"):
            f = Fixture(tenant)
            for actor, expected in zip(f.people, EXPECTED, strict=True):
                for number, op in enumerate(OPS, start=1):
                    with self.subTest(tenant=tenant, actor=actor.person, version=actor.version, op=op):
                        gate = f.gate()
                        reviewed = f.reviewed(gate)
                        pre = deepcopy(reviewed)
                        receipt = gate.audit_head
                        if number not in expected:
                            denied += 1
                            with self.assertRaises(Denied):
                                self.dispatch(f, gate, actor, op, reviewed)
                            self.assertNotIn("fields", gate.audit[-1])
                            self.assertNotIn("state", gate.audit[-1])
                            self.assertNotIn("rows", gate.audit[-1])
                        else:
                            allowed += 1
                            out = self.dispatch(f, gate, actor, op, reviewed)
                            self.assertNotIn("forbidden", str(out))
                            self.assertNotIn("private", str(out))
                            if number in (1, 2, 5):
                                self.assertEqual(out, [dict(currency="AUD", units=6, sales=3*f.sales)])
                            elif number in (3, 4):
                                self.assertEqual(out, [{k: row[k] for k in (*MONEY, "units")}
                                                       for row in f.rows[:3]])
                            elif number == 6:
                                self.assertEqual((out["state"], out["version"]), ("draft", 2))
                            elif number == 7:
                                self.assertEqual((out["state"], out["approver"]), ("approved", f.boss.person))
                            elif number == 8:
                                self.assertIn("action", out)
                            elif number == 9:
                                self.assertEqual(out, Grant("new-analyst", f.s, "analyst"))
                            elif number == 10:
                                self.assertNotIn(f.author.person, json.dumps(out))
                                self.assertNotIn("same-project", json.dumps(out))
                        self.assertEqual(pre, reviewed)
                        event = gate.audit[-1]
                        self.assertEqual(event["previous"], receipt)
                        self.assertEqual(event["grant"], actor.version)
                        self.assertEqual(event["op"], op)
                        self.assertIs(event["allowed"], number in expected)
                        self.assertTrue(gate.verify_audit(gate.audit, head=gate.audit_head))
                        # Even a denied approval must leave an approvable draft.
                        if op == "approve" and number not in expected:
                            self.assertEqual(gate.approve(f.boss, f.s, reviewed, source=SOURCE)["state"],
                                             "approved")
                        if op == "members":
                            replacement = Grant("new-analyst", f.s, "analyst")
                            if number in expected:
                                gate.require(replacement, f.s, "submit")
                            else:
                                with self.assertRaises(Denied):
                                    gate.require(replacement, f.s, "submit")
        self.assertEqual((allowed, denied), (26, 154))

    def test_finance_01_through_14_each_tenant(self):
        allowed = denied = 0
        for tenant in ("one", "two"):
            f = Fixture(tenant)
            for case in range(1, 15):
                with self.subTest(tenant=tenant, fin=case):
                    delegate = Grant("backup", f.s, "finance", until=110, delegate_for=f.finance.person)
                    alternative = {
                        6: replace(f.finance, scope=f.west), 7: replace(f.finance, scope=f.peer),
                        10: replace(f.finance, person=f.author.person), 11: replace(f.boss, person=f.finance.person),
                    }.get(case)
                    extras = [delegate] if case in (5, 14) else [alternative] if alternative else []
                    gate = f.gate(*extras, remove=[f.finance] if case in (5, 14) else [],
                                  now=110 if case == 14 else 100)
                    draft = f.submit(gate)
                    if case == 1:
                        self.assertEqual(gate.read(f.finance, f.s, "finance_read", f.rows),
                                         [{k: row[k] for k in MONEY} for row in f.rows[:3]])
                    elif case in (2, 3, 4, 5):
                        actor = delegate if case == 5 else f.finance
                        reason = "duplicate_refund" if case == 3 else None
                        reviewed = gate.review(actor, f.s, draft, source=SOURCE, approve=case != 3,
                                               reason=reason)
                        self.assertEqual(reviewed.get("return_reason"), reason)
                        self.assertEqual(reviewed["state"], "returned" if case == 3 else "reviewed")
                        self.assertEqual(reviewed["reviewer"], actor.person)
                        self.assertIsNone(reviewed["approver"])
                        if case == 4:
                            issued = gate.approve(f.boss, f.s, reviewed, source=SOURCE)
                            self.assertEqual(issued["state"], "approved")
                            self.assertEqual(gate.use(f.author, f.s, issued, source=SOURCE, as_of=DATE), RULE)
                        if case == 5:
                            self.assertEqual(reviewed["delegate_for"], f.finance.person)
                    else:
                        reviewed = None
                        if case in (11, 12, 13):
                            reviewed = gate.review(f.finance, f.s, draft, source=SOURCE, approve=case != 12)
                        with self.assertRaises(Denied):
                            if case in (6, 7):
                                gate.read(alternative, f.s, "finance_read", f.rows)
                            elif case == 8:
                                gate.read(f.finance, f.s, "finance_read", f.rows, fields=["contact"])
                            elif case == 9:
                                gate.read(f.finance, f.s, "export", f.rows)
                            elif case in (10, 14):
                                gate.review(alternative or delegate, f.s, draft, source=SOURCE)
                            elif case == 11:
                                gate.approve(alternative, f.s, reviewed, source=SOURCE)
                            elif case == 12:
                                gate.approve(f.boss, f.s, reviewed, source=SOURCE)
                            else:
                                gate.approve(f.boss, f.s, dict(reviewed, version=7), source=SOURCE)
                    if case <= 5:
                        allowed += 1
                    else:
                        denied += 1
                    self.assertIs(gate.audit[-1]["allowed"], case <= 5)
                    self.assertEqual(draft["state"], "draft")
                    self.assertTrue(gate.verify_audit(gate.audit, head=gate.audit_head))
        self.assertEqual((allowed, denied), (10, 18))

    def test_finance_negative_variants_and_expiration_between_review_and_approval(self):
        for tenant in ("one", "two"):
            f = Fixture(tenant)
            gate = f.gate()
            draft = f.submit(gate)
            with self.assertRaises(Denied):
                gate.approve(f.boss, f.s, draft, source=SOURCE)
            with self.assertRaises(Denied):
                gate.review(f.finance, f.s, draft, source="a"*64)
            approved = gate.review(f.finance, f.s, draft, source=SOURCE)
            for altered in (dict(approved, effective="2026-01-08"), dict(approved, state="approved"),
                            dict(approved, signature="0"*64), dict(approved, rules={"refund": "order"}),
                            dict(approved, reviewer=f.author.person), dict(approved, version=True)):
                with self.assertRaises(Denied):
                    gate.approve(f.boss, f.s, altered, source=SOURCE)
            with self.assertRaises(Denied):
                gate.approve(f.boss, f.s, approved, source="b"*64)
            with self.assertRaises(Denied):
                gate.approve(f.people[6], f.peer, approved, source=SOURCE)
            with self.assertRaises(Denied):
                gate.approve(f.dual, f.west, approved, source=SOURCE)
            gate.withdraw(f.finance)
            with self.assertRaises(Denied):
                gate.approve(f.boss, f.s, approved, source=SOURCE)
            for old in (f.author, f.finance):
                rotated = replace(old, version=2)
                changed = f.gate(rotated, remove=[old])
                with self.assertRaises(Denied):
                    changed.approve(f.boss, f.s, approved, source=SOURCE)
            substitute = Grant("sub", f.s, "finance", until=135, delegate_for=f.finance.person)
            interim = f.gate(substitute, remove=[f.finance])
            signed = interim.review(substitute, f.s, f.submit(interim), source=SOURCE)
            for future in (f.gate(substitute), f.gate(substitute, now=135, remove=[f.finance])):
                with self.assertRaises(Denied):
                    future.approve(f.boss, f.s, signed, source=SOURCE)
            self.assertEqual(interim.approve(f.boss, f.s, signed, source=SOURCE)["state"], "approved")

    def test_authority_changes_replay_limits_and_no_role_union(self):
        f = Fixture()
        gate = f.gate()
        for out_of_scope in (replace(f.dual, scope=f.s), replace(f.dual_other, scope=f.s),
                             replace(f.author, role="owner"), replace(f.boss, version=1),
                             replace(f.boss, scope=replace(f.s, project="different"))):
            with self.assertRaises(Denied):
                gate.require(out_of_scope, f.s, "report")
        for action in ("unknown", "create-admin", "charge", "SELECT"):
            with self.assertRaises(Denied):
                gate.require(f.boss, f.s, action)
        with self.assertRaises(Denied):
            gate.member_change(f.admin, f.s, replace(f.admin, role="owner"))
        with self.assertRaises(Denied):
            gate.member_change(f.admin, f.s, Grant("new", f.s, "admin"))
        gate.withdraw(f.boss)
        with self.assertRaises(Denied):
            gate.member_change(f.admin, f.s, f.boss)
        new = replace(f.boss, version=3)
        gate.member_change(f.admin, f.s, new)
        gate.require(new, f.s, "report")
        for outdated in (f.boss, f.people[-1]):
            with self.assertRaises(Denied):
                gate.read(outdated, f.s, "export", f.rows)

    def test_scheduled_rule_rechecks_all_signer_grants_on_activation(self):
        f = Fixture()
        runner = Grant("report-analyst", f.s, "analyst")
        initial = f.gate(runner)
        signed = f.issue(initial)
        for signer in (f.author, f.finance, f.boss):
            revised = replace(signer, version=signer.version + 1)
            for later in (f.gate(runner, now=123, remove=[signer]),
                          f.gate(runner, revised, now=123, remove=[signer])):
                with self.assertRaises(Denied):
                    later.use(runner, f.s, signed, source=SOURCE, as_of=DATE)
                self.assertFalse(later.audit[-1]["allowed"])
        self.assertEqual(f.gate(runner, now=123).use(runner, f.s, signed, source=SOURCE, as_of=DATE), RULE)

    def test_columns_small_groups_and_invalid_monetary_values(self):
        f = Fixture()
        subset = Grant("regional", f.s, "owner", columns=("product", "currency", "sales"))
        gate = f.gate(subset)
        for op in ("drill", "export"):
            actual = gate.read(subset, f.s, op, f.rows)
            self.assertEqual(actual, [dict(product="same-sku", currency="AUD", sales=f.sales)] * 3)
            for bad in ("contact", "payment", "variable_cost", "recovered_cost", "margin", "profit"):
                with self.assertRaises(Denied):
                    gate.read(subset, f.s, op, f.rows, fields=["currency", bad])
        with self.assertRaises(Denied):
            gate.read(f.author, f.s, "report", f.rows, fields=["currency", "profit"])
        for invalid in ([], f.rows[:2], [f.rows[0]] * 3, [dict(f.rows[0], currency="USD"), *f.rows[1:]],
                        [dict(f.rows[0], sales=True), *f.rows[1:]], [{}]):
            with self.assertRaises(Denied):
                gate.read(f.author, f.s, "report", invalid)

    def test_revocation_inside_read_returns_nothing_and_leaves_only_denial(self):
        f = Fixture()
        for op in ("report", "drill", "export", "alert"):
            gate = f.gate()

            def records():
                yield from f.rows
                gate.withdraw(f.boss)

            with self.assertRaises(Denied):
                gate.read(f.boss, f.s, op, records())
            self.assertFalse(gate.audit[-1]["allowed"])
            self.assertNotIn("rows", gate.audit[-1])
            with self.assertRaises(Denied):
                gate.read(f.boss, f.s, op, f.rows)

    def test_audit_binding_tamper_deletion_reordering_and_separate_heads(self):
        f = Fixture()
        gate = f.gate()
        gate.read(f.author, f.s, "report", f.rows)
        with self.assertRaises(Denied):
            gate.read(f.admin, f.s, "drill", f.rows)
        start = gate.audit_head
        more = Policy(f.members, SECRET, 101, audit_head=start)
        more.read(f.boss, f.s, "export", f.rows)
        events = gate.audit + more.audit
        head = more.audit_head
        self.assertTrue(more.verify_audit(more.audit, head=head, start=start))
        self.assertTrue(more.verify_audit(events, head=head))
        corrupted = deepcopy(events)
        corrupted[1]["allowed"] = True
        for invalid in (corrupted, events[:2], events[1:], events[::-1], events + events,
                        [dict(events[0], signature=1), *events[1:]]):
            self.assertFalse(more.verify_audit(invalid, head=head))
        for token in ("same-project", "same-sku", "masked-0", "forbidden", SOURCE,
                      "synthetic-policy-unit-test", "private", "creator"):
            self.assertNotIn(token, json.dumps(events))

    def test_versions_effective_date_retention_and_replay(self):
        f = Fixture()
        gate = f.gate()
        original = f.issue(gate)
        for record, source, period in ((original, SOURCE, "2026-01-04"),
                                       (original, SOURCE, "20260105"), (original, None, DATE),
                                       (original, "c"*64, DATE), (None, SOURCE, DATE)):
            with self.assertRaises(Denied):
                gate.use(f.author, f.s, record, source=source, as_of=period)
        external_rules = {"refund": "order"}
        later = f.submit(gate, version=2, rules=external_rules)
        external_rules["refund"] = "other"
        self.assertEqual(later["rules"], {"refund": "order"})
        rejected = gate.review(f.finance, f.s, later, source=SOURCE, approve=False)
        self.assertEqual(rejected["state"], "returned")
        with self.assertRaises(Denied):
            gate.review(f.finance, f.s, later, source=SOURCE)
        with self.assertRaises(Denied):
            gate.use(f.author, f.s, rejected, source=SOURCE, as_of=DATE)
        before = deepcopy(original)
        rules = gate.use(f.author, f.s, original, source=SOURCE, as_of=DATE)
        self.assertEqual(rules, RULE)
        rules.clear()
        self.assertEqual(original, before)
        revoked = gate.revoke(f.boss, f.s, original)
        self.assertEqual(original, before)
        for candidate in (original, revoked):
            with self.assertRaises(Denied):
                gate.use(f.boss, f.s, candidate, source=SOURCE, as_of=DATE)
        with self.assertRaises(Denied):
            gate.revoke(f.boss, f.s, original)

    def test_concurrent_approval_is_single_use_in_a_shared_transaction(self):
        f = Fixture()
        gate = f.gate()
        reviewed = f.reviewed(gate)
        barrier = Barrier(2)

        def approve():
            barrier.wait(timeout=3)
            try:
                return gate.approve(f.boss, f.s, reviewed, source=SOURCE)["state"]
            except Denied:
                return "rejected"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = [pool.submit(approve) for _ in range(2)]
            self.assertCountEqual([job.result(timeout=5) for job in outcomes], ["approved", "rejected"])
        self.assertEqual(sum(event["allowed"] for event in gate.audit if event["op"] == "approve"), 1)
        self.assertTrue(gate.verify_audit(gate.audit, head=gate.audit_head))
