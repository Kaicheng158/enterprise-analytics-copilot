"""Only the server may select scope, grants, parent evidence and aggregate."""

from contextlib import nullcontext
from uuid import UUID

from fastapi import BackgroundTasks, Cookie, Header
from pydantic import Field

from .brief_routes import boundary
from .models import ProductContract
from .regional import RegionalBrief


class FollowUp(ProductContract):
    question: str = Field(min_length=1, max_length=400)


def mount_regions(app, ds, cookie_name, read_principal, write_principal, grant, *, report_read=nullcontext):
    base = "/product-api/v2/projects/{project_id}/datasets/{revision_id}/briefs/{parent_id}/regions"
    session = Cookie(default=None, alias=cookie_name)
    csrf_header = Header(default=None, alias="X-CSRF-Token")

    @app.post(base)
    def submit(project_id: UUID, revision_id: UUID, parent_id: UUID, body: FollowUp,
               background: BackgroundTasks, token: str | None = session,
               csrf: str | None = csrf_header,
               key: str = Header(alias="Idempotency-Key", min_length=16, max_length=128)):
        with boundary():
            service = RegionalBrief(ds, write_principal(token, csrf), project_id,
                                    revision_id, parent_id, grant)
            reply = service.submit(body, key)
            if reply["status"] == "accepted":
                background.add_task(service.run, UUID(reply["task_id"]))
            return reply

    @app.get(base)
    def latest(project_id: UUID, revision_id: UUID, parent_id: UUID,
               token: str | None = session):
        with boundary():
            return RegionalBrief(ds, read_principal(token), project_id,
                                 revision_id, parent_id, grant).latest()

    @app.get(base + "/history")
    def history(
        project_id: UUID, revision_id: UUID, parent_id: UUID,
        before: UUID | None = None, token: str | None = session,
    ):
        with boundary():
            service = RegionalBrief(ds, read_principal(token), project_id, revision_id, parent_id, grant)
            return service.history(before)

    @app.get(base + "/{task_id}")
    def status(project_id: UUID, revision_id: UUID, parent_id: UUID, task_id: UUID,
               token: str | None = session):
        with boundary(), report_read():
            return RegionalBrief(ds, read_principal(token), project_id,
                                 revision_id, parent_id, grant).read(task_id)

    @app.post(base + "/{task_id}/resume")
    def resume(project_id: UUID, revision_id: UUID, parent_id: UUID, task_id: UUID,
               background: BackgroundTasks, token: str | None = session,
               csrf: str | None = csrf_header):
        with boundary():
            service = RegionalBrief(ds, write_principal(token, csrf), project_id,
                                    revision_id, parent_id, grant)
            execution = service.validate(task_id)
            if execution.status in ("pending", "running"):
                background.add_task(service.run, task_id)
            return dict(task_id=str(task_id), status=execution.status)
