"""Explicit project defaults for the local operating lab, never a file approval.

The project lock serializes writers across processes. Only the five allowed
preferences go to a separate, signed private file. A reset keeps an opaque
revision so an older tab cannot undo it. No migration of existing journals.
"""
import hmac
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
import psycopg
from starlette.concurrency import run_in_threadpool

from backend.product_facade.brief_routes import boundary
from backend.product_facade.studio_profile import private
from . import operating, weekly_store as store
from .reader import Stop, check
from .weekly_journal_routes import decode, payload, version_of


def _rules(value):
    check(type(value) is dict and value.keys() == {"basis", "currency", "age", "cycle", "zone"}, "confirm")
    check(value["basis"] in ("", "gross", "net") and value["zone"] == "UTC", "confirm")
    currency = value["currency"]
    check(type(currency) is str and (currency == "" or re.fullmatch("[A-Z]{3}", currency)), "confirm")
    operating.rules(dict(operating.DEFAULT, age=value["age"], cycle=value["cycle"]))


def _validate(op, body):
    if op == "load":
        check(not body, "confirm")
        return
    fields = {"version", "confirmed", "rules"} if op == "save" else {"version", "confirmed"}
    check(body.keys() == fields and body["confirmed"] is True, "confirm")
    version_of(body)
    if op == "save":
        _rules(body["rules"])


def _sign(profile, *parts):
    data = json.dumps(["operating-settings-v1", *parts], sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hmac.digest(profile.signing.encode(), data.encode(), "sha256").hex()


def _read(profile, path, scope):
    try:
        private(path)
    except FileNotFoundError:
        return scope, dict(version=_sign(profile, "empty", scope)[:32], rules=None, expires=0)
    with path.open("rb") as handle:
        data = handle.read(2049)
    try:
        check(len(data) <= 2048, "changed")
        doc = decode(data)
        signature = doc.pop("signature", None)
        check(type(signature) is str and signature.isascii()
              and hmac.compare_digest(signature, _sign(profile, "file", path.name, doc)), "changed")
        saved_scope = doc.pop("scope")
        check(doc.keys() == {"version", "rules", "expires"} and type(doc["expires"]) is int, "changed")
        version_of(doc)
        if doc["rules"] is not None:
            _rules(doc["rules"])
        return saved_scope, doc
    except (Stop, KeyError, ValueError, RecursionError):
        raise HTTPException(409, "operating_changed") from None


def _write(profile, path, scope, result):
    doc = dict(result, scope=scope)
    doc["signature"] = _sign(profile, "file", path.name, doc)
    with NamedTemporaryFile("w", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(doc, handle, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
            private(temp)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def _transact(profile, user, project_id, csrf, binding, op, body):
    try:
        with profile.connections() as conn, conn.transaction():
            conn.execute("SET LOCAL lock_timeout = '4s'")
            scope, deadline = store._scope(conn, profile, user, project_id, csrf)
            if scope != binding:
                raise HTTPException(409, "operating_changed")
            private(profile.root, directory=True)
            folder = profile.root / "operating-settings"
            folder.mkdir(mode=0o700, exist_ok=True)
            private(folder, directory=True)
            key = _sign(profile, "owner", str(user.user_id), str(project_id))
            path = folder / (key + ".json")
            previous, current = _read(profile, path, scope)
            now, active = conn.execute("""
                SELECT floor(extract(epoch FROM clock_timestamp()))::bigint, clock_timestamp()<%s
            """, (deadline,)).fetchone()
            if not active:
                raise HTTPException(403, "weekly_changed")
            # Purge stale rules on next authorized access. Do not recycle an
            # empty revision across rename, trash/restore or expiry.
            if previous != scope or (current["rules"] is not None and now >= current["expires"]):
                current = dict(version=uuid4().hex, rules=None, expires=0)
                _write(profile, path, scope, current)
            if op == "load":
                return current
            if body["version"] != current["version"]:
                raise HTTPException(409, "operating_changed")
            rules = body.get("rules")
            if rules == current["rules"] and op == "save":
                return current
            expires = (current["expires"] or now + store.TTL) if rules is not None else 0
            result = dict(version=uuid4().hex, rules=rules, expires=expires)
            _write(profile, path, scope, result)
            return result
    except (OSError, ValueError, psycopg.Error):
        raise HTTPException(503, "operating_resource") from None


def mount_preferences(app, base, profile, authorize_weekly, writer, session, csrf):
    if not store.operating_lab(profile):
        return

    @app.post(base + "/operating-settings/{op}", include_in_schema=False)
    async def endpoint(project_id: UUID, op: str, request: Request,
                       token: str | None = session, header: str | None = csrf):
        if (op not in ("load", "save", "clear") or request.url.query
                or not getattr(app.state, "enterprise_demo", False) or not store.operating_lab(profile)):
            raise HTTPException(404)
        binding = authorize_weekly(project_id, token, header, True)
        with boundary():
            user = writer(token, header)
        try:
            body = await payload(request)
            _validate(op, body)
        except (Stop, TimeoutError, ValueError):
            raise HTTPException(422, "operating_confirm") from None
        result = await run_in_threadpool(_transact, profile, user, project_id, header, binding, op, body)
        if authorize_weekly(project_id, token, header, True) != binding:
            raise HTTPException(409, "operating_changed")
        return JSONResponse(result, headers={"Cache-Control": "private, no-store"})
