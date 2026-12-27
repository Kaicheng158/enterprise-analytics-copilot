"""Request-local, deny-by-default policy for the isolated enterprise rehearsal.

Identity, membership, row labels, the approved rule schema and the latest stored
record come from the server. Reconstruct the policy with fresh grants under the
same lock as each effect. The store must CAS versions, retain revocations and
persist audit events (including rejected requests). Never accept a role, rules
record, raw table predicate or prior audit head from a web client.
"""

from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import date
import hmac
import json
import re
from threading import RLock


class Denied(PermissionError):
    """A uniform refusal. Details and business data stay outside public errors."""


def _check(ok):
    if not ok:
        raise Denied("enterprise_denied")


def _name(value):
    return type(value) is str and 0 < len(value) <= 200 and value == value.strip() and value.isprintable()


def _version(value):
    return type(value) is int and 1 <= value < 2**63


def _day(value):
    _check(type(value) is str)
    try:
        _check(date.fromisoformat(value).isoformat() == value)
    except ValueError:
        raise Denied("enterprise_denied") from None
    return value


def _encode(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (TypeError, ValueError, RecursionError):
        raise Denied("enterprise_denied") from None


def _hex(value):
    return type(value) is str and bool(re.fullmatch("[0-9a-f]{64}", value))


@dataclass(frozen=True)
class Scope:
    tenant: str
    department: str
    project: str

    def __post_init__(self):
        _check(all(_name(v) for v in (self.tenant, self.department, self.project)))


@dataclass(frozen=True)
class Grant:
    person: str
    scope: Scope
    role: str
    version: int = 1
    until: int | None = None
    columns: tuple[str, ...] | None = None
    delegate_for: str | None = None

    def __post_init__(self):
        _check(type(self.scope) is Scope and _name(self.person) and _name(self.role))
        _check(_version(self.version) and (self.until is None or _version(self.until)))
        if self.columns is not None:
            _check(type(self.columns) is tuple and all(_name(x) for x in self.columns))
        if self.delegate_for is not None:
            _check(self.role == "finance" and self.until is not None and _name(self.delegate_for)
                   and self.delegate_for != self.person)


_OPERATIONS = {
    "analyst": {"diagnose", "report", "submit"},
    "owner": {"diagnose", "report", "drill", "export", "alert", "approve", "act", "revoke"},
    "finance": {"finance_read", "review"},
    "executive": {"report"},
    "admin": {"members"},
    "auditor": {"audit"},
}
_KNOWN = set.union(*_OPERATIONS.values())
# Closed inputs in integer minor units. Never include buyer identity or raw
# order details. The finance row_id is a pre-masked reference.
_FINANCE = ("row_id", "product", "currency", "settled", "sales", "refund",
            "recovered_cost", "variable_cost")
_DETAIL = _FINANCE + ("units",)
_SUMMARY = ("currency", "units", "sales")
_ZERO = "0" * 64


class Policy:
    def __init__(self, grants, secret: bytes, now: int, *, audit_head=_ZERO):
        _check(type(secret) is bytes and len(secret) >= 16)
        _check(type(now) is int and now >= 0 and _hex(audit_head))
        self._secret = secret
        self._now = now
        self._head = audit_head
        self._lock = RLock()
        self._grants = {}
        self._latest = {}
        self.audit = []
        for grant in grants:
            _check(type(grant) is Grant)
            identity = (grant.scope, grant.person, grant.role)
            _check(identity not in self._grants)
            self._grants[identity] = grant
        self._grant_versions = {key: g.version for key, g in self._grants.items()}

    def _sign(self, domain, data):
        return hmac.digest(self._secret, _encode(["enterprise-v1", domain, data]), "sha256").hex()

    def _active(self, grant):
        if grant is None or (grant.until is not None and self._now >= grant.until):
            return False
        if grant.delegate_for:
            principal = self._grants.get((grant.scope, grant.delegate_for, "finance"))
            if principal and (principal.until is None or self._now < principal.until):
                return False
        return self._grants.get((grant.scope, grant.person, grant.role)) == grant

    def withdraw(self, grant):
        """Invalidate an actor in this transaction. Persistent revocation belongs to the store."""
        with self._lock:
            _check(type(grant) is Grant and self._active(grant))
            del self._grants[grant.scope, grant.person, grant.role]

    def _log(self, actor, scope, op, allowed, evidence, *, outcome=None):
        valid = type(actor) is Grant
        event = dict(at=self._now, op=op if type(op) is str and op in _KNOWN else "unknown",
                     allowed=allowed, actor=self._sign("person", actor.person if valid else None),
                     scope=self._sign("scope", asdict(scope) if type(scope) is Scope else None),
                     grant=actor.version if valid else None, previous=self._head)
        if outcome is not None:
            _check(outcome in ("ok", "denied", "budget", "cancelled", "timeout", "unavailable"))
            event["outcome"] = outcome
        if allowed:
            event.update(evidence)
        self._head = event["signature"] = self._sign("audit", event)
        self.audit.append(event)

    @property
    def audit_head(self):
        return self._head

    def verify_audit(self, events, *, head, start=_ZERO):
        """Verify against a separately retained head, including trailing deletions."""
        if not (_hex(head) and _hex(start)):
            return False
        previous = start
        try:
            for event in events:
                if type(event) is not dict or event.get("previous") != previous:
                    return False
                unsigned = event.copy()
                tag = unsigned.pop("signature", None)
                if not _hex(tag) or not hmac.compare_digest(tag, self._sign("audit", unsigned)):
                    return False
                previous = tag
        except (TypeError, Denied):
            return False
        return hmac.compare_digest(previous, head)

    def _authorize(self, actor, scope, op):
        _check(type(actor) is Grant and type(scope) is Scope and type(op) is str)
        _check(actor.scope == scope and op in _OPERATIONS.get(actor.role, ()) and self._active(actor))

    @contextmanager
    def _operation(self, actor, scope, op):
        with self._lock:
            evidence = {}
            ok = False
            try:
                self._authorize(actor, scope, op)
                yield evidence
                _check(self._active(actor))
                ok = True
            finally:
                self._log(actor, scope, op, ok, evidence)

    def require(self, actor, scope, op):
        """Operation permission only. Use workflow methods for state changes."""
        with self._operation(actor, scope, op):
            pass

    def _seal(self, record, evidence):
        key = (record["binding"], record["version"])
        tag = record["signature"] = self._sign("rules", record)
        self._latest[key] = tag
        evidence.update(version=record["version"], state=record["state"], rule_ref=tag)
        return record

    def _open(self, record, scope, state, source=None):
        _check(type(record) is dict)
        data = json.loads(_encode(record))
        tag = data.pop("signature", None)
        _check(_hex(tag) and hmac.compare_digest(tag, self._sign("rules", data)))
        _check(data["binding"] == self._sign("scope", asdict(scope)) and data["state"] == state)
        _check(data["updated"] <= self._now)
        key = (data["binding"], data["version"])
        _check(self._latest.get(key, tag) == tag)
        if source is not None:
            _check(_hex(source) and data["source"] == source)
        return data

    def _check_signer(self, record, scope, field, role):
        grant = self._grants.get((scope, record[field], role))
        _check(self._active(grant) and self._sign("grant", asdict(grant)) == record[field + "_grant"])

    def submit(self, actor, scope, *, version, source, rules, effective):
        with self._operation(actor, scope, "submit") as log:
            _check(_version(version) and _hex(source) and type(rules) is dict and rules)
            binding = self._sign("scope", asdict(scope))
            _check((binding, version) not in self._latest)
            encoded = _encode(rules)
            _check(len(encoded) <= 8192 and json.loads(encoded) == rules)
            record = dict(binding=binding, version=version, source=source, rules=json.loads(encoded),
                          effective=_day(effective), state="draft", updated=self._now, submitted=self._now,
                          author=actor.person, author_grant=self._sign("grant", asdict(actor)),
                          reviewer=None, approver=None, revoker=None)
            return self._seal(record, log)

    def review(self, actor, scope, record, *, source, approve=True, reason=None):
        with self._operation(actor, scope, "review") as log:
            _check(_hex(source) and type(approve) is bool)
            _check(reason is None or (not approve and reason in
                   ("duplicate_refund", "missing_evidence", "cost_basis", "source_mismatch")))
            next_record = self._open(record, scope, "draft", source)
            _check(actor.person != next_record["author"])
            self._check_signer(next_record, scope, "author", "analyst")
            next_record.update(state="reviewed" if approve else "returned", reviewer=actor.person,
                               reviewer_grant=self._sign("grant", asdict(actor)), delegate_for=actor.delegate_for,
                               updated=self._now, reviewed=self._now)
            if not approve:
                next_record["return_reason"] = reason or "needs_revision"
            return self._seal(next_record, log)

    def approve(self, actor, scope, record, *, source):
        with self._operation(actor, scope, "approve") as log:
            _check(_hex(source))
            next_record = self._open(record, scope, "reviewed", source)
            _check(actor.person not in (next_record["author"], next_record["reviewer"]))
            self._check_signer(next_record, scope, "author", "analyst")
            self._check_signer(next_record, scope, "reviewer", "finance")
            next_record.update(state="approved", approver=actor.person, updated=self._now, approved=self._now,
                               approver_grant=self._sign("grant", asdict(actor)))
            return self._seal(next_record, log)

    def revoke(self, actor, scope, record):
        with self._operation(actor, scope, "revoke") as log:
            next_record = self._open(record, scope, "approved")
            next_record.update(state="revoked", revoker=actor.person, updated=self._now, revoked=self._now)
            return self._seal(next_record, log)

    def use(self, actor, scope, record, *, source, as_of):
        with self._operation(actor, scope, "diagnose") as log:
            _check(_hex(source))
            active = self._open(record, scope, "approved", source)
            _check(_day(as_of) >= active["effective"])
            # A signature alone cannot activate a scheduled rule after the
            # author, reviewer or approver has lost authority. This rehearsal
            # requires fresh approval on any signer grant version change.
            for field, role in (("author", "analyst"), ("reviewer", "finance"), ("approver", "owner")):
                self._check_signer(active, scope, field, role)
            log.update(version=active["version"], rule_ref=record["signature"])
            return active["rules"]

    @staticmethod
    def _projection(actor, op, fields):
        summary = op in ("diagnose", "report", "alert")
        _check(summary or op in ("finance_read", "drill", "export"))
        columns = _SUMMARY if summary else (_FINANCE if op == "finance_read" else _DETAIL)
        if actor.columns is not None:
            columns = tuple(key for key in columns if key in actor.columns)
        if fields is not None:
            _check(type(fields) in (tuple, list) and all(type(x) is str for x in fields))
            _check(len(set(fields)) == len(fields) and set(fields) <= set(columns))
            columns = tuple(fields)
        _check(columns and ("currency" in columns or not any(k in columns for k in _FINANCE[4:])))
        return summary, columns

    def read(self, actor, scope, op, rows, *, fields=None):
        """Project pre-authorized synthetic rows. No user-supplied filters or SQL.

        Rows are a server-selected snapshot. Use whole-project summary only
        for analysts and executives so no cost can be recovered via a profit or
        margin field. The store still has to re-check before cache, export or
        alert delivery. Exported records here are JSON values, not CSV cells.
        """
        with self._operation(actor, scope, op) as log:
            summary, columns = self._projection(actor, op, fields)
            labels = asdict(scope)
            selected = []
            seen = set()
            for row in rows:
                _check(type(row) is dict and labels.keys() <= row.keys())
                if any(row[key] != value for key, value in labels.items()):
                    continue
                _check(_name(row.get("row_id")) and row["row_id"] not in seen)
                seen.add(row["row_id"])
                _check(all(key in row for key in columns))
                item = {key: row[key] for key in columns}
                for key, value in item.items():
                    if key in ("row_id", "product"):
                        _check(_name(value))
                    elif key == "settled":
                        _day(value)
                    elif key == "currency":
                        _check(type(value) is str and re.fullmatch("[A-Z]{3}", value))
                    else:
                        _check(type(value) is int)
                selected.append(item)
            if summary:
                _check(len(selected) >= 3 and "currency" in columns)
                _check(len({row["currency"] for row in selected}) == 1)
                result = {k: sum(row[k] for row in selected) for k in columns if k != "currency"}
                result["currency"] = selected[0]["currency"]
                selected = [result]
            log.update(fields=list(columns), rows=len(selected))
            return selected

    def member_change(self, actor, scope, replacement):
        """A member may not administer their own grants or mint new admins."""
        with self._operation(actor, scope, "members") as log:
            _check(type(replacement) is Grant and replacement.scope == scope)
            _check(actor.person != replacement.person and replacement.role in _OPERATIONS
                   and replacement.role != "admin")
            key = (scope, replacement.person, replacement.role)
            _check(replacement.version > self._grant_versions.get(key, 0))
            self._grants[key] = replacement
            self._grant_versions[key] = replacement.version
            log["subject"] = self._sign("person", replacement.person)
