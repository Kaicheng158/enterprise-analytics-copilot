"""Account-owned Studio project names and reversible archiving.

Use the existing project state so every dataset and raw-table authorization check
continues to reject archived projects. Only archives made by this workflow can
be restored here. The profile timestamp is a compare-and-swap token, separate
from the authorization version that binds uploads to the owner.
"""

from uuid import UUID
import unicodedata

from fastapi import Cookie, Header, HTTPException
from pydantic import Field, field_validator

from backend.auth.store import PostgresAuthStore
from backend.authorization.service import _project_write_lock_key
from backend.product_facade.brief_routes import boundary
from backend.product_facade.models import ProductContract, _display_name


class Change(ProductContract):
    expected_version: int = Field(gt=0, le=2**53 - 1)


class Rename(Change):
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def normalize(cls, value):
        if any(unicodedata.category(c) in ("Cc", "Cs") or
               "\u202a" <= c <= "\u202e" or "\u2066" <= c <= "\u2069" for c in value):
            raise ValueError("Invalid project name")
        name = " ".join(unicodedata.normalize("NFKC", value).split())
        return _display_name(name, max_length=120)


# Timestamp and audit entry are written in the same transaction. Do not list or
# reactivate an archive from a different owner, policy or authorization version.
_CATALOG = """
    SELECT profile.project_id, profile.display_name, project.state,
           (extract(epoch FROM profile.updated_at) * 1000000)::bigint,
           owner.authorization_version
    FROM product_facade.project_profiles profile
    JOIN product_auth.project_owners owner USING (project_id, owner_user_id)
    JOIN dataset_store.projects project ON project.project_id=profile.project_id
    JOIN product_auth.users account ON account.user_id=profile.owner_user_id
    JOIN product_auth.sessions s ON s.user_id=account.user_id
    WHERE account.user_id=%s AND s.session_id=%s AND s.state='active'
      AND s.expires_at>clock_timestamp() AND account.state='active' AND owner.state='active'
      AND (project.state='active' OR (project.state='archived' AND EXISTS (
          SELECT 1 FROM product_auth.authorization_audit_events event
          WHERE event.project_id=profile.project_id AND event.actor_user_id=profile.owner_user_id
            AND event.action='project_write' AND event.decision='allowed'
            AND event.authorization_version=owner.authorization_version
            AND event.reason_code='studio_trashed' AND event.created_at=profile.updated_at
      )))
"""


def _entry(project, name, state, version, *_):
    return dict(project_id=str(project), name=name, trashed=state == "archived", project_version=version)


def _change(ds, principal, project_id, body, action, csrf):
    ds._enabled()
    auth = ds._authorization
    auth._enabled()
    auth._validate_contract(principal, project_id)
    with ds._connection() as conn, conn.transaction():
        # Same lock order as project writes and owner revocation, including restore
        # where an active-project fence would reject even the rightful owner.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                     (_project_write_lock_key(project_id),))
        conn.execute("SELECT user_id FROM product_auth.users WHERE user_id=%s FOR SHARE",
                     (principal.user_id,))
        token = conn.execute(
            """SELECT csrf_token_hash FROM product_auth.sessions
               WHERE session_id=%s AND user_id=%s AND state='active' FOR SHARE""",
            (principal.session_id, principal.user_id),
        ).fetchone()
        if not token or not PostgresAuthStore(ds._connections).verify_csrf_hash(token[0], csrf):
            raise HTTPException(403, "project_session_changed")
        row = conn.execute(_CATALOG + """
            AND profile.project_id=%s
            FOR UPDATE OF profile, project, owner
        """, (principal.user_id, principal.session_id, project_id)).fetchone()
        if not row:
            raise HTTPException(404, "project_unavailable")
        _, name, state, version, access = row
        if body.expected_version != version or (state == "archived") != (action == "restore"):
            raise HTTPException(409, "project_changed")
        if action == "rename":
            name = body.name
        else:
            state = "archived" if action == "trash" else "active"
            conn.execute("""UPDATE dataset_store.projects
                            SET state=%s, updated_at=greatest(updated_at, clock_timestamp())
                            WHERE project_id=%s""", (state, project_id))
        now, updated = conn.execute("""
            UPDATE product_facade.project_profiles
            SET display_name=%s, updated_at=greatest(clock_timestamp(), updated_at + interval '1 microsecond')
            WHERE project_id=%s AND owner_user_id=%s
            RETURNING updated_at, (extract(epoch FROM updated_at) * 1000000)::bigint
        """, (name, project_id, principal.user_id)).fetchone()
        if auth._principal_user(conn, principal, ds._clock()) != principal.user_id:
            raise HTTPException(404, "project_unavailable")
        reason = {"trash": "studio_trashed", "restore": "studio_restored", "rename": "studio_renamed"}
        auth._audit(conn, principal=principal, project_id=project_id, action="project_write",
                    decision="allowed", reason_code=reason[action], now=now,
                    actor_user_id=principal.user_id, authorization_version=access)
        return _entry(project_id, name, state, updated)


def mount_projects(app, ds, cookie, reader, writer):
    base = "/product-api/v2/projects/{project_id}"
    session = Cookie(default=None, alias=cookie)
    csrf = Header(default=None, alias="X-CSRF-Token")

    @app.get("/product-api/v2/studio/projects")
    def studio_projects(token: str | None = session):
        principal = reader(token)
        with boundary():
            ds._enabled()
            ds._authorization._enabled()
            with ds._connection() as conn:
                rows = conn.execute(_CATALOG + " ORDER BY profile.created_at, profile.project_id",
                                    (principal.user_id, principal.session_id)).fetchall()
            return dict(user_id=str(principal.user_id), projects=[_entry(*row) for row in rows])

    def save(project_id, body, action, token, header):
        principal = writer(token, header)
        with boundary():
            return _change(ds, principal, project_id, body, action, header)

    @app.post(base + "/rename")
    def rename_project(project_id: UUID, body: Rename, token: str | None = session, header: str | None = csrf):
        return save(project_id, body, "rename", token, header)

    @app.post(base + "/trash")
    def trash_project(project_id: UUID, body: Change, token: str | None = session, header: str | None = csrf):
        return save(project_id, body, "trash", token, header)

    @app.post(base + "/restore")
    def restore_project(project_id: UUID, body: Change, token: str | None = session, header: str | None = csrf):
        return save(project_id, body, "restore", token, header)
