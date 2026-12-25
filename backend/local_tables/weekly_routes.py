"""Stateless weekly review. No account history, stored upload, API budget or planner."""

import asyncio
import hashlib
import hmac
import json
from pathlib import Path
import re
import tempfile
import time
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .preview import isolated_result
from .reader import Stop, check
from .weekly import ERRORS, LIMIT, MAX_RESPONSE, RULE, ZONES


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "confirm")
    return result


def options(request, op):
    headers = request.headers.getlist("X-Weekly")
    check(len(headers) == 1 and len(headers[0]) <= 1024, "confirm")
    try:
        values = json.loads(headers[0], object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise Stop("confirm") from None
    check(isinstance(values, dict), "confirm")
    if op == "inspect":
        check(not values, "confirm")
        return {}
    required = {"ticket", "until", "confirmed", "asOf", "zone", "basis"}
    if op == "evidence":
        required.add("receipt")
    check(set(values) == required and type(values["until"]) is int
          and values["confirmed"] is True and values["basis"] in ("gross", "net")
          and values["zone"] in ZONES and isinstance(values["asOf"], str)
          and len(values["asOf"]) == 16, "confirm")
    for key in required.intersection({"ticket", "receipt"}):
        check(isinstance(values[key], str) and re.fullmatch("[0-9a-f]{64}", values[key]), "confirm")
    return values


def analyze(data, fmt, op, choices):
    with tempfile.TemporaryDirectory(prefix="weekly-") as folder:
        path = Path(folder, "source." + fmt)
        path.write_bytes(data)
        response = isolated_result("backend.local_tables.weekly", path, dict(op=op, **choices),
                                   MAX_RESPONSE, 26)
        result = json.loads(response)
        if "error" in result:
            raise Stop(result["error"] if result["error"] in ERRORS else "format")
        return result


def mount_weekly(app, base, profile, authorize, session, csrf, slot):

    def sign(*parts):
        encoded = json.dumps([RULE, *parts], sort_keys=True, separators=(",", ":")).encode()
        return hmac.digest(profile.signing.encode(), encoded, "sha256").hex()

    @app.post(base + "/weekly/{fmt}/{op}")
    async def weekly(project_id: UUID, fmt: str, op: str, request: Request,
                     token: str | None = session, header: str | None = csrf):
        owner = authorize(project_id, token, header, True)
        if not slot.acquire(blocking=False):
            raise HTTPException(503, "weekly_busy")
        try:
            check(fmt in ("csv", "xlsx") and op in ("inspect", "check", "evidence")
                  and request.headers.get("content-type") == "application/octet-stream")
            opts = options(request, op)
            until = opts.get("until", int(time.time()) + 3600)
            check(time.time() < until, "expired")
            data = bytearray()
            async with asyncio.timeout(30):
                async for block in request.stream():
                    check(len(data) + len(block) <= LIMIT, "limit")
                    data.extend(block)
            check(data)
            digest = hashlib.sha256(data).hexdigest()
            ticket = sign("scope", owner, token, fmt, digest, until)
            if op != "inspect":
                check(hmac.compare_digest(ticket, opts["ticket"]), "changed")
            choices = {k: opts[k] for k in ("basis", "zone", "asOf") if k in opts}
            result = await run_in_threadpool(analyze, data, fmt, op, choices)
            result.update(revision=digest[:12], until=until, ticket=ticket)
            if op != "inspect":
                summary = {k: v for k, v in result.items() if k not in ("headers", "records")}
                receipt = sign("report", ticket, summary)
                if op == "evidence":
                    check(hmac.compare_digest(receipt, opts["receipt"]), "changed")
                    result.update(sourceSHA256=digest)
                result.update(receipt=receipt)
            check(authorize(project_id, token, header, True) == owner, "changed")
            check(time.time() < until, "expired")
            return JSONResponse(result, headers={"Cache-Control": "private, no-store"})
        except Stop as exc:
            code = str(exc)
            if code not in ERRORS | {"changed", "expired"}:
                code = "resource"
            status = {"expired": 410, "changed": 409, "limit": 413, "resource": 503}.get(code, 422)
            raise HTTPException(status, "weekly_" + code) from None
        except (OSError, MemoryError):
            raise HTTPException(503, "weekly_resource") from None
        finally:
            slot.release()
