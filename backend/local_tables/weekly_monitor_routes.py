"""Explicit, same-project monitoring. No general connector or user-defined queries."""

import asyncio
import time
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.product_facade.brief_routes import boundary
from . import weekly_mail, weekly_monitor as monitor, weekly_store
from .reader import Stop
from .weekly_journal_routes import payload


def mount_monitor(app, base, profile, authorize, writer, session, csrf):
    if not weekly_store.disposable(profile.root):
        return
    monitor.install(app, profile)
    if getattr(profile, "origin", None) in ("http://127.0.0.1:18856", "http://127.0.0.1:18857"):
        from . import enterprise_demo
        app.state.enterprise_demo = True

        @app.post(base + "/enterprise/{op}", include_in_schema=False)
        async def lab(project_id: UUID, op: str, request: Request, token: str | None = session,
                      header: str | None = csrf):
            return await perform(enterprise_demo.access, project_id, op, request, token, header)


    @app.post(base + "/weekly-monitor/{op}", include_in_schema=False)
    async def endpoint(project_id: UUID, op: str, request: Request, token: str | None = session,
                       header: str | None = csrf):
        return await perform(monitor.access, project_id, op, request, token, header)

    @app.post(base + "/weekly-mail/{op}", include_in_schema=False)
    async def mail(project_id: UUID, op: str, request: Request, token: str | None = session,
                   header: str | None = csrf):
        return await perform(weekly_mail.access, project_id, op, request, token, header)

    async def perform(action, project_id, op, request, token, header):
        if (not getattr(app.state, "weekly_examples", None) or request.url.query
                or not weekly_store.disposable(profile.root)):
            raise HTTPException(404, "weekly_unavailable")
        owner = authorize(project_id, token, header, True)
        with boundary():
            user = writer(token, header)
        try:
            params = await payload(request)
        except (Stop, UnicodeError, asyncio.TimeoutError) as exc:
            if str(exc) == "limit":
                raise HTTPException(413, "weekly_limit") from None
            raise HTTPException(422, "weekly_confirm") from None
        result = await run_in_threadpool(action, profile, user, project_id, owner,
                                         header, op, params, registration=getattr(app.state, "registration", None))
        if authorize(project_id, token, header, True) != owner:
            raise HTTPException(409, "weekly_changed")
        if result["expires"] and result["expires"] <= time.time():
            raise HTTPException(410, "weekly_expired")
        return JSONResponse(result, headers={"Cache-Control": "private, no-store"})
