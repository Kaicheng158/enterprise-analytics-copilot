"""Project-scoped replay of the immutable original. No access to the general analysis journal."""
import hmac
import json
import time
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .operating_import import CONTRACT, MAX_OUTPUT
from .preview import isolated_result
from .reader import Stop
from .weekly_journal_routes import payload
from .weekly_store import operating_lab


def mount_import_check(app, base, profile, authorize, session, csrf, snapshot, slot):
    if not operating_lab(profile):
        return

    @app.get("/studio/operating-trial.xlsx", include_in_schema=False)
    def local_trial():
        from fastapi.responses import Response
        from .clean_export import EXPORT_TYPES
        from .operating_fixture import workbook
        if not getattr(app.state,"enterprise_demo",False):
            raise HTTPException(404)
        return Response(workbook(), media_type=EXPORT_TYPES["xlsx"], headers={
            "Cache-Control":"no-store", "Content-Disposition":'attachment; filename="operating-trial.xlsx"',
            "X-Content-Type-Options":"nosniff"})

    @app.post(base + "/{uid}/operating/{op}", include_in_schema=False)
    async def replay(project_id: UUID, uid: UUID, op: str, request: Request,
                     token: str | None = session, header: str | None = csrf):
        if op not in ("inspect","check") or request.url.query or not getattr(app.state,"enterprise_demo",False):
            raise HTTPException(404)
        owner = authorize(project_id,token,header,True)
        binding = authorize(project_id,token,header,True,weekly=True)
        path, meta = snapshot(uid,owner)
        try:
            body = await payload(request)
        except (Stop, TimeoutError):
            raise HTTPException(422,"operating_confirm") from None
        fields = {"ticket","choices"} if op=="check" else set()
        if body.keys()!=fields or (fields and not isinstance(body["choices"],dict)):
            raise HTTPException(422,"operating_confirm")
        signed = json.dumps([CONTRACT,binding,token,uid.hex,meta["digest"],meta["until"]]).encode()
        ticket = hmac.digest(profile.signing.encode(),signed,"sha256").hex()
        if fields:
            supplied = body["ticket"]
            if not isinstance(supplied,str) or not supplied.isascii() or not hmac.compare_digest(ticket,supplied):
                raise HTTPException(409,"operating_changed")
        if not slot.acquire(blocking=False):
            raise HTTPException(409,"preview_busy")
        try:
            options = dict(digest=meta["digest"],choices=body.get("choices"))
            data = await run_in_threadpool(isolated_result,"backend.local_tables.operating_import",
                                           path,options,MAX_OUTPUT,min(960, max(1, meta['until'] - time.time())))
            document = json.loads(data)
            if "error" in document:
                reason = document["error"]
                raise HTTPException({"limit":413,"changed":409}.get(reason,422),"operating_"+reason)
            if (authorize(project_id,token,header,True,weekly=True)!=binding or
                    snapshot(uid,authorize(project_id,token,header,True))!=(path,meta) or time.time()>=meta["until"]):
                raise HTTPException(409,"operating_changed")
            document.update(ticket=ticket,revision=meta["digest"][:12],until=meta["until"])
            return JSONResponse(document,headers={"Cache-Control":"private, no-store"})
        except (Stop,ValueError,OSError):
            raise HTTPException(503,"resource") from None
        finally:
            slot.release()
