"""Project-scoped replay of the immutable original. No access to the general analysis journal."""
import hmac
import json
import re
import time
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.product_facade.brief_routes import boundary
from . import rolling_journal as rolling, weekly_journal as journal, weekly_routes as weekly, weekly_store as store
from .operating_import import CONTRACT, MAX_OUTPUT, ROLLING_OUTPUT
from .preview import isolated_result
from .reader import Stop
from .weekly_journal_routes import payload
from .weekly_store import operating_lab


def mount_import_check(app, base, profile, authorize, session, csrf, snapshot, slot, writer):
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
        retain = op in ("save", "next")
        if retain and not getattr(app.state, "weekly_examples", None):
            raise HTTPException(404, "weekly_unavailable")
        if (not retain and op not in ("inspect","check")) or request.url.query or not getattr(app.state,"enterprise_demo",False):
            raise HTTPException(404)
        owner = authorize(project_id,token,header,True)
        binding = authorize(project_id,token,header,True,weekly=True)
        path, meta = snapshot(uid,owner)
        try:
            body = await payload(request)
        except (Stop, TimeoutError):
            raise HTTPException(422,"operating_confirm") from None
        fields = {"ticket","choices"} if op != "inspect" else set()
        if retain:
            fields.update(("consent", "version"))
        if body.keys()!=fields or (fields and not isinstance(body["choices"],dict)):
            raise HTTPException(422,"operating_confirm")
        signed = json.dumps([CONTRACT,binding,token,uid.hex,meta["digest"],meta["until"]]).encode()
        ticket = hmac.digest(profile.signing.encode(),signed,"sha256").hex()
        if fields:
            supplied = body["ticket"]
            if not isinstance(supplied,str) or not supplied.isascii() or not hmac.compare_digest(ticket,supplied):
                raise HTTPException(409,"operating_changed")

        def recheck():
            if (authorize(project_id,token,header,True,weekly=True)!=binding or
                    snapshot(uid,authorize(project_id,token,header,True))!=(path,meta) or time.time()>=meta["until"]):
                raise HTTPException(409,"operating_changed")

        async def access(expected=None, change=None):
            return await run_in_threadpool(store.transact, profile, user, project_id, expected, change,
                                           binding=binding, csrf=header)

        if not slot.acquire(blocking=False):
            raise HTTPException(409,"preview_busy")
        try:
            options = dict(digest=meta["digest"],choices=body.get("choices"))
            if retain:
                if body["consent"] is not True or type(body["version"]) is not str:
                    raise HTTPException(422, "operating_confirm")
                choices = options["choices"]
                chosen = choices.get("chosen")
                if type(chosen) is not dict or "products" not in chosen:
                    raise HTTPException(422, "weekly_rule")
                # Other modules are transient. Never retain unrelated rows or mappings.
                choices["chosen"] = {"products": chosen["products"]}
                with boundary():
                    user = writer(token, header)
                version, _, doc = await access()
                if body["version"] != version or (op == "save") != (doc is None):
                    raise HTTPException(409, "weekly_changed")
                if doc and doc["baseline"]["rule"] != rolling.RULE:
                    raise HTTPException(422, "weekly_rule")
                if choices.get("period", "pair") not in (("single",) if doc else ("pair", "recent")):
                    raise HTTPException(422, "weekly_period")
                key = weekly.sign(profile, "rolling-row-id-v1", binding, doc["source"] if doc else meta["digest"])
                options["rolling"] = dict(key=key, summaryOnly=True, watch=doc["watch"] if doc else [], prior=doc["ids"] if doc else "")
                # A different file cannot supply an authoritative copy of the prior week.
                if doc and doc["baseline"]["transactions"] and doc["source"] == meta["digest"] and doc.get("projection"):
                    if doc["projection"] != rolling.projection(choices):
                        raise HTTPException(422, "weekly_rule")
                    options["rolling"]["adjacent"] = True
            data = await run_in_threadpool(isolated_result,"backend.local_tables.operating_import",
                                           path,options,ROLLING_OUTPUT if retain else MAX_OUTPUT,
                                           min(960, max(1, meta['until'] - time.time())))
            document = await run_in_threadpool(json.loads, data)
            del data
            if "error" in document:
                reason = document["error"]
                raise HTTPException({"limit":413,"changed":409}.get(reason,422),"operating_"+reason)
            recheck()
            if retain:
                # A same-file review can encounter a bad row that was outside
                # the earlier window. Expose coordinates, never raw values.
                if not document.get("rolling") and document["gaps"]:
                    _, cell, reason = document["gaps"][0]
                    if reason in {"date_measure", "money", "date", "currency", "missing", "duplicate",
                                  "units", "formula", "boolean"}:
                        position = cell if re.fullmatch(r"[A-Z]{0,2}[1-9][0-9]{0,6}", cell) else ""
                        raise HTTPException(422, dict(code="operating_issue", cell=position, reason=reason))
                now = int(time.time())
                if doc is None:
                    updated, matched = rolling.start(document, choices, meta["digest"], now), None
                else:
                    updated, matched = rolling.append_week(doc, document, choices, meta["digest"], now)

                def commit(current):
                    # Store checks the version, actor, grant, CSRF and lease under lock.
                    if time.time() >= meta["until"]:
                        raise HTTPException(410, "weekly_expired")
                    return updated

                saved = await access(version, commit)
                recheck()
                now = int(time.time())
                if now >= saved[1]:
                    raise HTTPException(410, "weekly_expired")
                document = journal.public(*saved, now)
                if matched is not None:
                    document["matchedRevision"] = matched
                return JSONResponse(document, headers={"Cache-Control": "private, no-store"})
            document.update(ticket=ticket,revision=meta["digest"][:12],until=meta["until"])
            return JSONResponse(document,headers={"Cache-Control":"private, no-store"})
        except (Stop,ValueError,OSError):
            raise HTTPException(503,"resource") from None
        finally:
            slot.release()
