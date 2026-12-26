"""Replay the signed two-week report, then compare a confirmed, adjacent W2 in memory."""

import hashlib
import time
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import weekly_routes
from .reader import check
from .weekly import LIMIT


def mount_followup(app, base, profile, authorize, session, csrf, slot):

    @app.post(base + "/weekly/{fmt}/followup")
    async def followup(project_id: UUID, fmt: str, request: Request,
                       token: str | None = session, header: str | None = csrf):
        owner = authorize(project_id, token, header, True)
        with weekly_routes.weekly_slot(slot):
            check(fmt in ("csv", "xlsx"))
            opts = weekly_routes.options(request, "followup")
            until, split = opts["until"], opts["split"]

            def recheck():
                check(authorize(project_id, token, header, True) == owner, "changed")
                check(time.time() < until, "expired")

            check(time.time() < until, "expired")
            body = await weekly_routes.read_body(request, split + LIMIT)
            check(len(body) > split, "confirm")
            recheck()
            source = await weekly_routes.report(profile, owner, token, body[:split], fmt,
                                                "evidence", opts, until)
            recheck()
            check(all(week["days"] == 7 for item in source["items"] for week in item["weeks"]),
                  "coverage")
            choices = {key: source[key] for key in ("basis", "zone", "asOf", "end", "currency")}
            choices.update(nextAsOf=opts["nextAsOf"], products=[i["product"] for i in source["items"]],
                           ids=[r["values"][0].strip() for r in source["records"]])
            if "nextMapping" in opts:
                choices["mapping"] = opts["nextMapping"]
            data = body[split:]
            digest = hashlib.sha256(data).hexdigest()
            result = await run_in_threadpool(weekly_routes.analyze, data, opts["nextFormat"],
                                             "followup", choices)
            weeks = result.pop("weeks")
            result.update({k: source[k] for k in ("ticket", "until", "basis", "zone", "asOf",
                                                   "revision", "rule", "receipt")})
            result.update(nextRevision=digest[:12], items=[
                dict(product=i["product"], baseline=i["weeks"][1], current=weeks[i["product"]])
                for i in source["items"]
            ])
            if "nextMapping" in opts:
                result["nextMapping"] = opts["nextMapping"]
            result["followupReceipt"] = weekly_routes.sign(
                profile, "followup-v1", opts["nextFormat"], digest, result)
            recheck()
            return JSONResponse(result, headers={"Cache-Control": "private, no-store"})
