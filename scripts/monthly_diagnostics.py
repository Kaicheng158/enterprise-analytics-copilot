"""Closed diagnostics for isolated monthly tests. No headers, URLs, IDs or payloads."""

from datetime import UTC, datetime
import json
import time
from unittest.mock import patch

from backend.datasets import ParseFailure
from backend.datasets import persistence
from backend.product_facade import datasets


class DriverFailure(Exception):
    def __init__(self, stage):
        self.stage = stage
        super().__init__(stage)


def read_frame(stream):
    line = stream.readline()
    if not line:
        raise DriverFailure("driver_eof")
    try:
        obj = json.loads(line)
    except ValueError:
        raise DriverFailure("driver_json") from None
    if not isinstance(obj, dict):
        raise DriverFailure("driver_type")
    if "failure" in obj:
        allowed = (
            "login",
            "project",
            "upload",
            "not_ready",
            "form_hidden",
            "answer",
            "confirm",
            "reopen",
            "workspace",
            "driver",
            "watchdog",
        )
        raise DriverFailure(obj["failure"] if obj["failure"] in allowed else "driver")
    return obj


def clock():
    return time.monotonic(), time.time()


def duration(start):
    mono, wall = clock()
    return dict(seconds=round(mono - start[0], 4), calendar=round(wall - start[1], 4))


def diagnostics(h):
    start = clock()
    h.events = []

    def record(**entry):
        h.events.append(
            dict(
                **entry,
                **duration(start),
                auth_offset=round(
                    (h.auth._clock() - datetime.now(UTC)).total_seconds()
                ),
            )
        )

    def wrap(module, phase):
        original = module.parse_file

        def parse(*args, **kw):
            try:
                result = original(*args, **kw)
            except ParseFailure as err:
                record(
                    phase=phase,
                    parse=(
                        err.code
                        if err.code
                        in {
                            "worker_failure",
                            "parse_timeout",
                            "memory_guard_unavailable",
                            "resource_limit",
                            "invalid_file",
                            "result_limit",
                            "invalid_result",
                        }
                        else "rejected"
                    ),
                    stage=getattr(err, "worker_stage", None),
                    reason=getattr(err, "worker_reason", None),
                )
                raise
            record(phase=phase, parse="ok")
            return result

        hook = patch.object(module, "parse_file", parse)
        hook.start()
        h.addCleanup(hook.stop)

    wrap(datasets, "validate")
    wrap(persistence, "persist")

    @h.app.middleware("http")
    async def inspect(request, call_next):
        tail = request.url.path.rstrip("/").split("/")[-1]
        if tail in (
            "projects",
            "datasets",
            "briefs",
            "resume",
            "session",
            "login",
            "register",
            "preview",
        ):
            phase = tail
        elif "/briefs/" in request.url.path:
            phase = "status"
        elif request.url.path.startswith("/product-api/"):
            phase = "metadata"
        else:
            return await call_next(request)
        try:
            response = await call_next(request)
        except Exception:
            record(phase=phase, http=500)
            raise
        record(phase=phase, http=response.status_code)
        return response


def check(response, expected, stage):
    if response.status_code not in expected:
        raise AssertionError(f"{stage} http={response.status_code}")
    return response.json()
