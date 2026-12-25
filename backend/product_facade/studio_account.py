"""Only the signed-in Studio user's display name can be changed here."""

import json

from fastapi import Cookie, Header, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend.auth.models import AuthServiceError, RegisterRequest


def _fields(pairs):
    fields = dict(pairs)
    if len(pairs) != 2 or set(fields) != {"display_name", "expected_display_name"}:
        raise ValueError
    for value in fields.values():
        if type(value) is not str or not 1 <= len(value) <= 80 or "\x00" in value:
            raise ValueError
        value.encode("utf-8")  # Reject unpaired surrogates in escaped JSON strings.
    return fields


async def profile_edit(request: Request):
    # Do not echo client field names or raw validation errors.
    media = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if request.url.query or media != "application/json":
        raise HTTPException(422, "profile_invalid")
    data = bytearray()
    async for block in request.stream():
        if len(data) + len(block) > 4096:
            raise HTTPException(422, "profile_invalid")
        data.extend(block)
    try:
        body = json.loads(data.decode("utf-8"), object_pairs_hook=_fields)
        if type(body) is not dict:
            raise ValueError
        name = RegisterRequest.normalize_display_name(body["display_name"])
        if len(name) > 80:  # NFKC can expand a single input character.
            raise ValueError
        return body["expected_display_name"], name
    except (ValueError, RecursionError):
        raise HTTPException(422, "profile_invalid") from None


def mount_profile(app, store, cookie, writer, service_error):
    @app.post("/product-api/v2/profile", include_in_schema=False)
    async def save_profile(request: Request,
                           token: str | None = Cookie(default=None, alias=cookie),
                           csrf: str | None = Header(default=None, alias="X-CSRF-Token")):
        expected, name = await profile_edit(request)

        def save():
            principal = writer(token, csrf)
            try:
                saved = store.update_display_name(principal, csrf, expected, name)
            except AuthServiceError as error:
                raise service_error(error) from None
            if saved is None:
                raise HTTPException(409, "profile_changed")
            return {"display_name": saved}

        return await run_in_threadpool(save)
