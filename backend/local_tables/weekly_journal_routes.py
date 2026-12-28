"""Explicit retention in the disposable login preview. No requests to a planner."""

import asyncio
import json
import re
import time
from threading import BoundedSemaphore
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.product_facade.brief_routes import boundary
from . import weekly_journal as journal, weekly_routes as weekly, weekly_store as store
from .reader import Stop, check


def decode(value):
    try:
        obj = json.loads(value, object_pairs_hook=weekly.unique)
    except (ValueError, RecursionError):
        raise Stop("confirm") from None
    check(type(obj) is dict, "confirm")
    return obj


async def payload(request):
    check(request.headers.get("content-type", "").split(";")[0] == "application/json", "confirm")
    data = bytearray()
    async with asyncio.timeout(10):
        async for block in request.stream():
            check(len(data) + len(block) <= 8192, "limit")
            data.extend(block)
    return decode(data)


def version_of(opts):
    version = opts.get("version")
    check(type(version) is str and re.fullmatch("[a-f0-9]{32}", version), "confirm")
    return version


def mount_journal(app, base, profile, authorize, writer, session, csrf, slot):
    if not store.rehearsal(profile.root):
        return
    path = base + "/weekly-journal/{op}"
    # A large replay can occupy the preview worker for minutes. Give journal
    # commands a separate, bounded lane so another session can still withdraw
    # consent. Each write is fenced by the journal version under the DB lock.
    commands = BoundedSemaphore(1)

    @app.post(path, include_in_schema=False)
    @app.post(path + "/{fmt}", include_in_schema=False)
    async def endpoint(project_id: UUID, op: str, request: Request, fmt: str | None = None,
                       token: str | None = session, header: str | None = csrf):
        if (not getattr(app.state, "weekly_examples", None) or not store.rehearsal(profile.root)
                or request.url.query):
            raise HTTPException(404, "weekly_unavailable")
        owner = authorize(project_id, token, header, True)
        with boundary():
            user = writer(token, header)

        async def access(expected=None, change=None):
            return await run_in_threadpool(store.transact, profile, user, project_id, expected,
                                           change, binding=owner, csrf=header)

        def row_key(digest):
            return weekly.sign(profile, "weekly-row-id-v1", owner, digest)

        async def save():
            check(request.headers.getlist("X-Retain") == [journal.RETENTION], "confirm")
            opts = weekly.options(request, "evidence")
            until = opts["until"]
            check(time.time() < until, "expired")
            # Snapshot before accepting the upload. A concurrent erase must
            # invalidate this request, not make it look like a new baseline.
            version = (await access())[0]
            data = await weekly.read_body(request)
            source = await weekly.report(profile, owner, token, data, fmt, "evidence", opts, until)
            new = journal.start(source, row_key(source["sourceSHA256"]), int(time.time()))

            def insert(current):
                check(time.time() < until, "expired")
                if current:
                    check(current["source"] == new["source"] and current["ids"] == new["ids"]
                          and current["baseline"] == new["baseline"],
                          "changed")
                    return current
                return new

            return await access(version, insert)

        notice = {}

        async def followup():
            values = request.headers.getlist("X-Weekly")
            check(len(values) == 1 and len(values[0]) <= 1024, "confirm")
            opts = decode(values[0])
            mapping = weekly.validate_mapping(opts.pop("mapping")) if "mapping" in opts else None
            check(set(opts) == {"version", "confirmed", "rule", "basis", "currency", "zone", "nextAsOf"}
                  and opts["confirmed"] is True and type(opts["nextAsOf"]) is str
                  and len(opts["nextAsOf"]) == 16, "confirm")
            expected = version_of(opts)
            version, _, doc = await access()
            check(doc and version == expected, "changed")
            choices = journal.next_options(doc, opts, row_key(doc["source"]), int(time.time()))
            if mapping:
                choices["mapping"] = mapping
            data = await weekly.read_body(request)
            result = await run_in_threadpool(weekly.analyze, data, fmt, "followup", choices)
            updated, previous = journal.append_week(doc, result, data, int(time.time()))
            if previous is not None:
                notice["matchedRevision"] = previous
            # The entire update depends on this exact pre-parse document version.
            return await access(version, lambda current: updated)

        async def command():
            opts = await payload(request)
            if op == "load":
                check(not opts, "confirm")
                return await access()
            version = version_of(opts)
            if op == "record":
                check(set(opts) == set(journal.FIELDS) | {"version", "consent"}
                      and opts["consent"] is True, "confirm")
                return await access(version, lambda current: journal.append_record(
                    current, opts, int(time.time())))
            check(op in ("erase", "forget-actions") and set(opts) == {"version", "confirmed"}
                  and opts["confirmed"] is True, "confirm")
            return await access(version, lambda current: None if op == "erase" else dict(current, records=[]))

        uses_worker = op in {"save", "next"}
        with weekly.weekly_slot(slot if uses_worker else commands):
            if uses_worker:
                check(fmt in ("csv", "xlsx"), "confirm")
                result = await (save() if op == "save" else followup())
            else:
                check(fmt is None, "confirm")
                result = await command()
            check(authorize(project_id, token, header, True) == owner, "changed")
            now = int(time.time())
            check(not result[1] or now < result[1], "expired")
            return JSONResponse(journal.public(*result, now) | notice, headers={"Cache-Control": "private, no-store"})
