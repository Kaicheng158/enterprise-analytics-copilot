"""One short-lived, signed document per project in the disposable rehearsal.

Only call after weekly_store._scope has locked the project and verified the
current session in this transaction. A separate signed head survives loss of
the document. It is not a defence against simultaneous rollback of both
tables. A logical backup contains plaintext synthetic data: keep it in memory.
"""

from dataclasses import dataclass
import hmac
import json
import re
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from .enterprise_policy import Denied, _check, _encode, _hex

TTL = 3600
EMPTY = ("", 0, None)
_LIMIT = 2 * 1024 * 1024


def provision(conn):
    conn.execute("""
        CREATE TABLE product_facade.enterprise_head (
            project_id uuid PRIMARY KEY, owner_user_id uuid NOT NULL,
            binding text NOT NULL, version text NOT NULL, expires bigint NOT NULL,
            seal text NOT NULL, signature text NOT NULL,
            FOREIGN KEY (project_id, owner_user_id)
                REFERENCES product_auth.project_owners(project_id, owner_user_id) ON DELETE CASCADE
        )
    """)
    conn.execute("""
        CREATE TABLE product_facade.enterprise_vault (
            project_id uuid PRIMARY KEY, owner_user_id uuid NOT NULL,
            version text NOT NULL, data jsonb NOT NULL CHECK (jsonb_typeof(data)='object'),
            FOREIGN KEY (project_id, owner_user_id)
                REFERENCES product_auth.project_owners(project_id, owner_user_id) ON DELETE CASCADE
        )
    """)
    conn.execute("REVOKE ALL ON product_facade.enterprise_head, product_facade.enterprise_vault FROM PUBLIC")


@dataclass(frozen=True)
class _Head:
    binding: str
    version: str
    expires: int
    seal: str  # Empty only on a tombstone.

    def fields(self):
        return self.binding, self.version, self.expires, self.seal


def _document(data):
    """Round-trip through a bounded JSON schema stable under jsonb storage."""
    _check(type(data) is dict)
    raw = _encode(data)
    _check(len(raw) <= _LIMIT)

    def validate(v, depth):
        _check(depth <= 48)
        if type(v) is dict:
            for key, value in v.items():
                _check(type(key) is str)
                validate(key, depth + 1)
                validate(value, depth + 1)
        elif type(v) is list:
            for child in v:
                validate(child, depth + 1)
        elif type(v) is str:
            _check("\x00" not in v and not re.search("[\ud800-\udfff]", v))
        else:
            # No floating-point business amounts or implicit type conversion.
            _check(v is None or type(v) in (int, bool))

    validate(data, 0)
    return json.loads(raw)


class _Vault:
    def __init__(self, conn, ids, binding, now, secret):
        _check(type(secret) is bytes and len(secret) >= 16 and _hex(binding))
        _check(type(now) is int and 0 <= now < 2**63 - TTL)
        _check(type(ids) is tuple and len(ids) == 2)
        try:
            self.ids = tuple(str(UUID(str(uid))) for uid in ids)
        except ValueError:
            raise Denied("enterprise_denied") from None
        self.conn, self.secret, self.binding, self.now = conn, secret, binding, now

    def _sign(self, purpose, fields):
        raw = _encode(["enterprise-vault-v1", purpose, self.ids, fields])
        return hmac.digest(self.secret, raw, "sha256").hex()

    def _locks(self):
        h = self.conn.execute("""
            SELECT binding, version, expires, seal, signature FROM product_facade.enterprise_head
            WHERE project_id=%s AND owner_user_id=%s FOR UPDATE
        """, self.ids).fetchone()
        row = self.conn.execute("""
            SELECT version, data FROM product_facade.enterprise_vault
            WHERE project_id=%s AND owner_user_id=%s FOR UPDATE
        """, self.ids).fetchone()
        if h is None:
            _check(row is None)
            return None, None
        head = _Head(*h[:4])
        _check(_hex(h[4]) and hmac.compare_digest(h[4], self._sign("head", head.fields())))
        if row is None:
            return head, None
        _check(head.seal and row[0] == head.version)
        data = _document(row[1])
        _check(hmac.compare_digest(head.seal, self._sign("document", data)))
        return head, data

    def _put_head(self, previous, head):
        values = (*head.fields(), self._sign("head", head.fields()))
        if previous is None:
            changed = self.conn.execute("""
                INSERT INTO product_facade.enterprise_head
                    (project_id, owner_user_id, binding, version, expires, seal, signature)
                    VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
            """, (*self.ids, *values))
        else:
            changed = self.conn.execute("""
                UPDATE product_facade.enterprise_head SET binding=%s, version=%s, expires=%s,
                    seal=%s, signature=%s
                WHERE project_id=%s AND owner_user_id=%s AND version=%s
            """, (*values, *self.ids, previous.version))
        _check(changed.rowcount == 1)

    def _insert(self, head, data):
        changed = self.conn.execute("""
            INSERT INTO product_facade.enterprise_vault (project_id, owner_user_id, version, data)
            VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING
        """, (*self.ids, head.version, Jsonb(data)))
        _check(changed.rowcount == 1)

    def _erase(self, head, present):
        if present:
            changed = self.conn.execute("""
                DELETE FROM product_facade.enterprise_vault
                WHERE project_id=%s AND owner_user_id=%s AND version=%s
            """, (*self.ids, head.version))
            _check(changed.rowcount == 1)
        dead = _Head(self.binding, uuid4().hex, 0, "")
        self._put_head(head, dead)
        return dead

    def current(self):
        head, data = self._locks()
        if head and head.seal:
            if head.expires <= self.now or head.binding != self.binding:
                head = self._erase(head, data is not None)
                data = None
            else:
                _check(data is not None and head.expires <= self.now + TTL)
        return head, data

    def save(self, version, data):
        previous, old = self.current()
        _check(version == (previous.version if old is not None else ""))
        if data is None:
            if old is not None:
                self._erase(previous, True)
            return EMPTY[:2]
        data = _document(data)
        seal = self._sign("document", data)
        if old is not None and hmac.compare_digest(seal, previous.seal):
            return previous.version, previous.expires
        expires = previous.expires if old is not None else self.now + TTL
        head = _Head(self.binding, uuid4().hex, expires, seal)
        self._put_head(previous, head)
        if old is None:
            self._insert(head, data)
        else:
            changed = self.conn.execute("""
                UPDATE product_facade.enterprise_vault SET version=%s, data=%s
                WHERE project_id=%s AND owner_user_id=%s AND version=%s
            """, (head.version, Jsonb(data), *self.ids, previous.version))
            _check(changed.rowcount == 1)
        return head.version, expires

    def backup(self):
        head, data = self.current()
        _check(data is not None)
        return _encode([self._sign("backup", head.fields()), data])

    def restore(self, blob):
        _check(type(blob) is bytes and len(blob) <= _LIMIT + 128)
        head, old = self._locks()
        _check(old is None and head and head.seal and head.binding == self.binding
               and self.now < head.expires <= self.now + TTL)
        try:
            document = json.loads(blob.decode("ascii"))
        except (ValueError, RecursionError):
            raise Denied("enterprise_denied") from None
        _check(type(document) is list and len(document) == 2 and blob == _encode(document))
        tag, data = document
        _check(_hex(tag) and hmac.compare_digest(tag, self._sign("backup", head.fields())))
        data = _document(data)
        _check(hmac.compare_digest(head.seal, self._sign("document", data)))
        self._insert(head, data)
        return head.version, head.expires, data


def load(conn, ids, binding, now, *, secret):
    head, data = _Vault(conn, ids, binding, now, secret).current()
    return EMPTY if data is None else (head.version, head.expires, data)


def save(conn, ids, binding, now, version, data, *, secret):
    return _Vault(conn, ids, binding, now, secret).save(version, data)


def backup(conn, ids, binding, now, *, secret):
    return _Vault(conn, ids, binding, now, secret).backup()


def restore(conn, ids, binding, now, blob, *, secret):
    return _Vault(conn, ids, binding, now, secret).restore(blob)
