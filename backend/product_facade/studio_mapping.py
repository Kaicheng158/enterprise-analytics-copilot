"""Transient Studio file inspection. No asset, job or retained source is created."""
from uuid import UUID

from fastapi import Cookie, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend.datasets.models import FileSpec, ParseSettings
from backend.datasets.parser import ParseFailure
from backend.datasets.service import parse_file
from .brief_routes import boundary

from .column_roles import evidence


def inspect(raw, fmt, limit):
    spec = FileSpec(project_id="inspection", dataset_id="preview", filename="data."+fmt)
    try:
        dataset = parse_file(raw, spec, ParseSettings(enabled=True, max_bytes=limit))
    except ParseFailure as error:
        if error.code in {"worker_failure", "parse_timeout", "resource_limit", "memory_guard_unavailable"}:
            raise HTTPException(503, "inspection") from None
        raise HTTPException(422, "schema") from None
    if len(dataset.tables) != 1 or not 2 <= len(dataset.tables[0].columns) <= 3:
        raise HTTPException(422, "schema")
    table, = dataset.tables
    result = []
    for i, column in enumerate(table.columns):
        hint = evidence(column.name)
        sample = next((row[i].value for row in table.rows if row[i].value), "")
        result.append(dict(name=column.name, role=hint.role, unit=hint.unit,
                           issue=hint.issue, symbol=hint.symbol,
                           incompatible_amount=hint.incompatible_amount, sample=sample[:48]))
    return {"fields": result}


def mount_inspection(app, ds, cookie, writer):
    @app.post("/product-api/v2/projects/{project_id}/studio-inspect/{fmt}")
    async def preview(project_id: UUID, fmt: str, request: Request,
                      token: str | None = Cookie(default=None, alias=cookie),
                      csrf: str | None = Header(default=None, alias="X-CSRF-Token")):
        principal = writer(token, csrf)
        limit = ds._settings.max_file_bytes
        if fmt not in ("csv", "xlsx"):
            raise HTTPException(422, "schema")
        with boundary():
            ds.get_project(principal, project_id)
            data = bytearray()
            async for chunk in request.stream():
                if len(data)+len(chunk) > limit:
                    raise HTTPException(413, "upload")
                data.extend(chunk)
            result = await run_in_threadpool(inspect, bytes(data), fmt, limit)
            ds.get_project(writer(token, csrf), project_id)
            return result
