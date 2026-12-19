"""Owner-scoped revision retirement for the scoped local Workspace."""

from pathlib import Path
import re
from tempfile import gettempdir
from typing import Literal
from uuid import UUID

from fastapi import Cookie, Header
from pydantic import Field

from backend.datasets.lifecycle import PrivateDatasetLifecycleService
from backend.datasets.lifecycle_models import DatasetLifecycleSettings
from backend.datasets.persistence_models import PersistenceFailure
from .brief_routes import boundary
from .models import ProductContract


class RevisionAction(ProductContract):
    action: Literal["expire", "delete", "retry"]
    confirm_revision: str = Field(min_length=36, max_length=36)


def revoke_tasks(connection, project_id, asset_revision):
    """Fence parent and child writes in the same transaction as the tombstone."""
    connection.execute(
        """UPDATE product_auth.project_task_bindings b
           SET state='revoked',revoked_at=statement_timestamp(),updated_at=statement_timestamp()
           FROM agent_runtime.executions e
           WHERE b.execution_id=e.execution_id AND b.state='active' AND b.project_id=%s
             AND e.plan_json->'binding'->>'asset_revision_id'=%s""",
        (project_id, str(asset_revision)),
    )


def mount_retention(app, ds, cookie_name, read_principal, write_principal, studio_profile=None):
    root = Path(ds._settings.storage_root).resolve()
    with ds._connections() as connection:
        database = connection.execute("SELECT current_database()").fetchone()[0]
        if studio_profile is not None:
            studio_profile.check_storage(ds, connection)
        elif not (re.fullmatch(r"eac_test_product_upload_[a-f0-9]{32}", database)
                and connection.info.host in {"localhost", "127.0.0.1", "::1"}
                and root.parent == Path(gettempdir()).resolve()
                and root.name.startswith("regional-private-")):
            raise ValueError("Disposable local Workspace required")

    lifecycle = PrivateDatasetLifecycleService(
        ds._connections, ds._persistence._blobs,
        settings=DatasetLifecycleSettings(enabled=True), on_invalidate=revoke_tasks,
    )
    app.state.retention = lifecycle
    base = "/product-api/v2/projects/{project_id}/retention"
    session = Cookie(default=None, alias=cookie_name)
    header = Header(default=None, alias="X-CSRF-Token")

    def statuses(principal, project_id):
        ds._authorization.require_project(principal, project_id, action="project_read")
        with ds._connections() as connection:
            rows = connection.execute(
                """SELECT d.dataset_revision_id,a.revision_number,
                          CASE WHEN a.state='ready' THEN 'expired' ELSE a.state END
                   FROM dataset_store.asset_revisions a
                   JOIN dataset_store.dataset_revisions d
                     ON (a.project_id,a.revision_id)=(d.project_id,d.asset_revision_id)
                   WHERE a.project_id=%s AND (a.state IN ('expired','deleting','deleted')
                     OR (a.state='ready' AND a.retention_until<=clock_timestamp()))
                   ORDER BY a.created_at DESC,a.revision_id""", (project_id,),
            ).fetchall()
        ds._authorization.require_project(principal, project_id, action="project_read")
        return {"items": [dict(id=r, version=v, state=s) for r, v, s in rows]}

    @app.get(base)
    def read(project_id: UUID, token: str | None = session):
        principal = read_principal(token)
        with boundary():
            return statuses(principal, project_id)

    @app.post(base + "/{revision_id}")
    def change(project_id: UUID, revision_id: UUID, body: RevisionAction,
               token: str | None = session, csrf: str | None = header):
        principal = write_principal(token, csrf)
        with boundary(), ds._authorization.project_write_fence(principal, project_id):
            if body.confirm_revision != str(revision_id):
                raise ValueError("Confirmation mismatch")
            with ds._connections() as connection:
                row = connection.execute(
                    """SELECT asset_revision_id,state FROM dataset_store.dataset_revisions
                       WHERE project_id=%s AND dataset_revision_id=%s""",
                    (project_id, revision_id),
                ).fetchone()
            if not row or (body.action == "retry" and row[1] not in {"deleting", "deleted"}):
                raise ValueError("Unavailable")
            if body.action == "expire":
                lifecycle.expire_now(project_id, row[0], trusted_local=True)
            else:
                operation = lifecycle.mark_for_deletion(project_id, row[0], trusted_local=True)
                if operation.state != "completed":
                    try:
                        lifecycle.resume_deletion(operation.operation_id, trusted_local=True)
                    except PersistenceFailure as error:
                        if error.code not in {"deletion_incomplete", "deletion_lease_active"}:
                            raise
            return statuses(principal, project_id)
