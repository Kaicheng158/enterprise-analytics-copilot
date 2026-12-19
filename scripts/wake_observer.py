"""W1 test-only observer. No payloads, URLs, identifiers, exceptions or SQL."""
from contextlib import contextmanager
from contextvars import ContextVar
import time
from types import SimpleNamespace
from unittest.mock import patch

import psycopg

from scripts.verify_monthly_brief import local_server
from scripts.studio_restart_checks import state


@contextmanager
def observed(profile, row):
    app = state.application(profile)
    current = ContextVar("wake_request", default=None)
    connect = psycopg.connect

    def measured(*args, **kwargs):
        event = current.get()
        if event is None:
            return connect(*args, **kwargs)
        start = time.monotonic()
        try:
            return connect(*args, **kwargs)
        finally:
            event["opens"] += 1
            event["connect_ms"] += (time.monotonic()-start)*1000

    @app.middleware("http")
    async def observe(request, call_next):
        setup = request.method == "POST" and request.url.path.endswith("/datasets") and row.get("uploads")
        if not setup and row["passed"] != [1]:
            return await call_next(request)
        path = request.url.path
        phase = ("identity" if path == "/auth-api/my-workspace" else
                 "versions" if path.endswith("/datasets") else
                 "regional" if "/regions/" in path else
                 "monthly" if "/briefs/" in path else
                 "analysis" if "/studio/" in path else "other")
        start = time.monotonic()
        event = dict(phase=phase, opens=0, connect_ms=0, status=0)
        if setup:
            setup[-1]["server"] = event
            event["phase"] = "upload"
        else:
            row.setdefault("server", []).append(event)
        token = current.set(event)
        try:
            response = await call_next(request)
            event["status"] = response.status_code
            return response
        finally:
            current.reset(token)
            event["connect_ms"] = round(event["connect_ms"])
            event["elapsed_ms"] = round((time.monotonic()-start)*1000)

    with patch.object(psycopg, "connect", measured), local_server(SimpleNamespace(app=app), 8836):
        yield
