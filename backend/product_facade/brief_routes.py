"""Local-only routes for the default-off monthly sales slice."""

from contextlib import contextmanager, nullcontext
import logging
from uuid import UUID

from fastapi import BackgroundTasks, Cookie, Header, HTTPException
from pydantic import Field

from .brief import BriefService, Unverified
from .brief_policy import MESSAGES, Reject
from .models import ProductContract


class Question(ProductContract):
    question: str = Field(min_length=1, max_length=400)
    confirmation: str | None = Field(default=None, pattern=r"^[0-9]{10}\.[0-9a-f]{64}$")


@contextmanager
def boundary():
    try:
        yield
    except HTTPException:
        raise
    except Exception as error:
        code = getattr(error, "code", None)
        if code == "idempotency_key_conflict":
            raise HTTPException(
                409, dict(code="brief_conflict", message="提交内容已变化，请重新提问。")
            ) from None
        logging.getLogger(__name__).info("brief_unavailable %s", type(error).__name__)
        raise HTTPException(
            409 if isinstance(error, Unverified) else 404,
            dict(
                code="brief_unavailable",
                message="无法核验权限、修订或证据。请重新打开已授权的修订。",
            ),
        ) from None


def mount_briefs(app, ds, cookie_name, read_principal, write_principal, *, report_read=nullcontext):
    base = "/product-api/v2/projects/{project_id}/datasets/{revision_id}/briefs"
    session = Cookie(default=None, alias=cookie_name)
    csrf_header = Header(default=None, alias="X-CSRF-Token")

    @app.post(base)
    def submit(
        project_id: UUID,
        revision_id: UUID,
        body: Question,
        background: BackgroundTasks,
        token: str | None = session,
        csrf: str | None = csrf_header,
        key: str = Header(alias="Idempotency-Key", min_length=16, max_length=128),
    ):
        principal = write_principal(token, csrf)
        with boundary():
            try:
                service = BriefService(ds, principal, project_id, revision_id)
                response = service.submit(body, key)
            except Reject as refusal:
                reason = refusal.args[0]
                return dict(
                    status="unsupported", reason=reason, message=MESSAGES[reason]
                )
            if response["status"] == "accepted":
                background.add_task(service.run, UUID(response["task_id"]))
            return response

    @app.get(base)
    def latest(project_id: UUID, revision_id: UUID, token: str | None = session):
        with boundary():
            return BriefService(
                ds, read_principal(token), project_id, revision_id
            ).latest()

    @app.get(base + "/history")
    def history(
        project_id: UUID, revision_id: UUID,
        before: UUID | None = None, token: str | None = session,
    ):
        with boundary():
            service = BriefService(ds, read_principal(token), project_id, revision_id)
            return service.history(before)

    @app.get(base + "/{task_id}")
    def status(
        project_id: UUID, revision_id: UUID, task_id: UUID, token: str | None = session
    ):
        with boundary(), report_read():
            return BriefService(
                ds, read_principal(token), project_id, revision_id
            ).read(task_id)

    @app.post(base + "/{task_id}/resume")
    def resume(
        project_id: UUID,
        revision_id: UUID,
        task_id: UUID,
        background: BackgroundTasks,
        token: str | None = session,
        csrf: str | None = csrf_header,
    ):
        with boundary():
            service = BriefService(
                ds, write_principal(token, csrf), project_id, revision_id
            )
            execution = service.validate(task_id)
            if execution.status in ("pending", "running"):
                background.add_task(service.run, task_id)
            return dict(task_id=str(task_id), status=execution.status)
