"""One signed, time-limited journal per project, only in local rehearsals."""

from copy import deepcopy
from hashlib import sha256
import hmac
import json
from pathlib import Path
from tempfile import gettempdir
from uuid import uuid4

from fastapi import HTTPException
import psycopg
from psycopg.types.json import Jsonb

from backend.auth.store import PostgresAuthStore
from backend.authorization.service import _project_write_lock_key
from backend.product_facade.studio_profile import PRACTICE_HOME, PRACTICE_PORT, profile_port

TTL = 28 * 86400
EMPTY = ("", 0, None)


def disposable(root):
    return (root.parent == Path(gettempdir()).resolve()
            and root.name.startswith("eac-studio-tables-") and profile_port(root) == 8846)


def rehearsal(root):
    return root == PRACTICE_HOME or disposable(root)


def operating_lab(profile):
    origin = getattr(profile, "origin", None)
    if profile.root == PRACTICE_HOME:
        return origin == f"http://127.0.0.1:{PRACTICE_PORT}"
    return disposable(profile.root) and origin in ("http://127.0.0.1:18856", "http://127.0.0.1:18857")


def provision(conn, root):
    if rehearsal(root):
        conn.execute("""
            CREATE TABLE product_facade.weekly_journal (
                project_id uuid PRIMARY KEY, owner_user_id uuid NOT NULL,
                binding text NOT NULL, version text NOT NULL, expires bigint NOT NULL,
                data jsonb NOT NULL CHECK (jsonb_typeof(data)='object'),
                signature text NOT NULL,
                FOREIGN KEY (project_id, owner_user_id)
                    REFERENCES product_auth.project_owners(project_id, owner_user_id) ON DELETE CASCADE
            )
        """)
        conn.execute("REVOKE ALL ON product_facade.weekly_journal FROM PUBLIC")


def _scope(conn, profile, user, project_id, csrf):
    # Same lock order as project rename/archive and account recovery. Lock an
    # existing owner even when the journal doesn't exist yet (first writer).
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                 (_project_write_lock_key(project_id),))
    conn.execute("SELECT user_id FROM product_auth.users WHERE user_id=%s FOR SHARE", (user.user_id,))
    row = conn.execute("""
        SELECT s.csrf_token_hash, s.expires_at, owner.authorization_version,
               (extract(epoch FROM p.updated_at) * 1000000)::bigint
        FROM product_facade.project_profiles p
        JOIN product_auth.project_owners owner USING (project_id, owner_user_id)
        JOIN dataset_store.projects project ON project.project_id=p.project_id
        JOIN product_auth.users account ON account.user_id=p.owner_user_id
        JOIN product_auth.sessions s ON s.user_id=account.user_id
        WHERE p.project_id=%s AND account.user_id=%s AND s.session_id=%s
          AND account.state='active' AND s.state='active' AND s.expires_at>clock_timestamp()
          AND owner.state='active' AND project.state='active'
        FOR SHARE OF s, p, project, owner
    """, (project_id, user.user_id, user.session_id)).fetchone()
    if not row or not csrf or not PostgresAuthStore(profile.connections).verify_csrf_hash(row[0], csrf):
        raise HTTPException(403, "weekly_changed")
    _, deadline, grant, edit = row
    scope = f"{grant}/{project_id}/{user.user_id}/workspace/weekly/{edit}"
    return sha256(scope.encode()).hexdigest(), deadline


def _sign(profile, binding, version, expires, data):
    text = json.dumps(["weekly-journal-v1", binding, version, expires, data],
                      sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hmac.digest(profile.signing.encode(), text.encode(), "sha256").hex()


def _save(conn, profile, ids, binding, current, expected, change, now):
    version, expires, old = current
    if expected is None and change is None:
        return current
    if expected != version or change is None:
        raise HTTPException(409, "weekly_changed")
    new = change(deepcopy(old))
    if new == old:
        return current
    if new is None:
        conn.execute("DELETE FROM product_facade.weekly_journal WHERE project_id=%s AND owner_user_id=%s", ids)
        return EMPTY
    version = uuid4().hex
    expires = expires or now + TTL
    signature = _sign(profile, binding, version, expires, new)
    if old is None:
        conn.execute("""
            INSERT INTO product_facade.weekly_journal
                (project_id, owner_user_id, binding, version, expires, data, signature)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (*ids, binding, version, expires, Jsonb(new), signature))
    else:
        changed = conn.execute("""
            UPDATE product_facade.weekly_journal SET version=%s, data=%s, signature=%s
            WHERE project_id=%s AND owner_user_id=%s AND binding=%s AND version=%s
        """, (version, Jsonb(new), signature, *ids, binding, expected))
        if changed.rowcount != 1:
            raise HTTPException(409, "weekly_changed")
    return version, expires, new


def transact(profile, user, project_id, expected, change, *, binding, csrf):
    """Read with (None, None), create with an empty version, otherwise compare and swap.

    change receives a copy and must do local document operations only. No
    source parsing, network calls or user interaction while holding locks.
    """
    if not rehearsal(profile.root):
        raise HTTPException(403, "weekly_changed")
    ids = (project_id, user.user_id)
    try:
        with profile.connections() as conn, conn.transaction():
            conn.execute("SET LOCAL lock_timeout = '4s'")
            scope, deadline = _scope(conn, profile, user, project_id, csrf)
            if binding != scope:
                raise HTTPException(409, "weekly_changed")
            row = conn.execute("""
                SELECT binding, version, expires, data, signature FROM product_facade.weekly_journal
                WHERE project_id=%s AND owner_user_id=%s FOR UPDATE
            """, ids).fetchone()
            now, active = conn.execute("""
                SELECT floor(extract(epoch FROM clock_timestamp()))::bigint, clock_timestamp()<%s
            """, (deadline,)).fetchone()
            if not active:
                raise HTTPException(403, "weekly_changed")
            if row and (row[0] != scope or row[2] <= now):
                # A changed grant or profile (including trash+restore) never
                # revives the old journal. Commit deletion before reporting.
                conn.execute("DELETE FROM product_facade.weekly_journal WHERE project_id=%s AND owner_user_id=%s", ids)
            else:
                if row and not hmac.compare_digest(row[4].encode(), _sign(profile, *row[:4]).encode()):
                    raise HTTPException(409, "weekly_changed")
                result = _save(conn, profile, ids, scope, row[1:4] if row else EMPTY, expected, change, now)
                if not conn.execute("SELECT clock_timestamp()<%s", (deadline,)).fetchone()[0]:
                    raise HTTPException(403, "weekly_changed")
                if row and not conn.execute("SELECT clock_timestamp()<to_timestamp(%s)", (row[2],)).fetchone()[0]:
                    raise HTTPException(410, "weekly_expired")
                return result
    except (psycopg.Error, OSError):
        raise HTTPException(503, "weekly_resource") from None
    raise HTTPException(410, "weekly_expired")
