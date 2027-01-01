"""Local-only, session or dedicated workspace staging. An opt-in aggregate journal is limited to disposable demos."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext, suppress
import fcntl
import base64
import hashlib
import hmac
import json
import re
import shutil
import signal
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Cookie, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.product_facade.brief_routes import boundary
from backend.worker_memory import worker_sample
from backend.planning.table_scope import OFFLINE
from .brief import MAX_TEXT, investigate_brief
from .forecast_guidance import is_guidance
from .clean_export import EXPORT_TYPES
from .preview import PAGE_ROWS, isolated_page
from .ranking import check_basis, oversized_items
from .reader import MAX_BYTES, MAX_COLS, MAX_ROWS, MAX_SHEETS, Stop, work_units
from .worker import BASIS, write
from .requirements import history_view, needs_review


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    indexes: list[int] = Field(min_length=1, max_length=MAX_SHEETS)


class Preparation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ticket: str = Field(pattern="^[0-9a-f]{64}$")
    duplicates: Literal["keep", "remove"] | None = None
    incomplete: Literal["exclude"] | None = None


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    keys: list[str] = Field(min_length=1, max_length=128)


class Question(BaseModel):
    live: bool = False
    local_review: bool = False
    funding: Literal["platform", "byok"] | None = None
    access_version: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    previous: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


RETRY_REASONS = frozenset({
    "resource", "interrupted", "import_timeout", "import_memory", "import_monitor", "import_output",
})

# Preserve the overall raw upload budget of the original eight 64 MiB slots.
MAX_SOURCE_BYTES = 512 * 1024**2


def _stored_sizes(root, pending):
    """Refresh on admission so a restarted service counts existing uploads."""
    stored = {}
    for other in root.iterdir():
        if other in pending or other.is_symlink():
            continue
        for name in ("input.csv", "input.xlsx"):
            path = other / name
            if not path.is_symlink() and path.is_file():
                stored[other] = stored.get(other, 0) + path.stat().st_size
    return stored


def _progress_units(folder):
    # Read only our private, atomically replaced progress. Do not grant CPU
    # or wall time from file length, client headers or requested offsets.
    if folder is not None and (folder / "input.csv").is_file():
        with suppress(OSError, ValueError):
            state = load(folder / "progress")
            if (isinstance(state, dict)
                    and state.get("stage") in ("processing", "confirming", "scan", "summarize")):
                return work_units(state.get("rows"))
    return 1


def _monitor_import(child, start, folder=None):
    allowance = 240
    while child.poll() is None:
        time.sleep(0.25)
        if child.poll() is not None:
            break
        elapsed = time.monotonic() - start
        if elapsed > allowance:
            allowance = 240 * _progress_units(folder)
            if elapsed > allowance:
                return "import_timeout"
        try:
            rss = int(worker_sample(child, 2))
        except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, OverflowError):
            rss = None
        # A worker can finish between polling and sampling.
        if child.poll() is not None:
            break
        if rss is None or rss <= 0:
            return "import_monitor"
        if rss > 768 * 1024:
            return "import_memory"
    return None


def _exit_reason(code):
    if code in (-signal.SIGXCPU, -signal.SIGALRM):
        return "import_timeout"
    if code == -signal.SIGXFSZ:
        return "import_output"
    return "interrupted"


def process(folder):
    # The child holds this lock even if the Web process disappears.
    with (folder / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        start = time.monotonic()
        cmd = [sys.executable, "-B", "-m", "backend.local_tables.worker", str(folder)]
        try:
            child = subprocess.Popen(
                cmd,
                cwd=Path(__file__).resolve().parents[2],
                pass_fds=(lock.fileno(),),
                env={"PATH": "/usr/bin:/bin", "PYTHONNOUSERSITE": "1"},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            write(folder / "progress", dict(stage="failed", reason="interrupted"))
            return
        with child:
            reason = None
            try:
                reason = _monitor_import(child, start, folder)
            finally:
                if child.poll() is None:
                    child.kill()
                code = child.wait()
                if reason or code:
                    write(folder / "progress", dict(stage="failed", reason=reason or _exit_reason(code)))


def mount(app, ds, cookie, reader, writer, profile, *, planner=OFFLINE, live=None, hybrid=None):
    from backend.product_facade.studio_profile import durable_tables

    from .model_access import public_report
    if hybrid is not None:
        from .model_access import guard_question
        if live is not None or planner is not None:
            raise ValueError("Only one Studio planning mode can be active")
    durable = durable_tables(profile.root)
    root = profile.root / "tables"
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_mode & 0o077:
        raise ValueError("Private workspace required")
    pool = ThreadPoolExecutor(1)
    busy, guard = set(), threading.RLock()
    pending, stored = {}, {}
    app.router.add_event_handler("shutdown", pool.shutdown)
    base = "/product-api/v2/projects/{project_id}/tables"
    session = Cookie(default=None, alias=cookie)
    csrf = Header(default=None, alias="X-CSRF-Token")

    def authorize(project, token, header=None, write_access=False, *, paid=False, weekly=False):
        with boundary():
            user = writer(token, header) if write_access else reader(token)
            if weekly:
                access, version = ds.get_versioned_project(user, project)
            else:
                access = ds.get_project(user, project)
            if paid and hybrid is None and (live is None or not live.allows(profile, user.user_id)):
                raise HTTPException(503, "live_off")
            binding = "workspace" if durable else user.session_id
            # Only ephemeral confirmations expire on rename, trash or restore.
            # Persistent uploads and history must remain recoverable.
            if weekly:
                binding = f"{binding}/weekly/{version}"
            return hashlib.sha256(
                f"{access.authorization_version}/{project}/{user.user_id}/{binding}".encode()
            ).hexdigest()

    from .operating_preferences import mount_preferences
    from .weekly_journal_routes import mount_journal
    from .weekly_monitor_routes import mount_monitor
    from .weekly_routes import mount_weekly
    from .weekly_followup import mount_followup

    preview_slot = threading.BoundedSemaphore(1)
    # Private, immutable worker replies for a whole-file comparison and a
    # follow-up. Keep at most two per Studio (16 MiB), never on disk. This
    # cache is guarded like the report and cannot extend the original lease.
    replays = OrderedDict()

    def discard_replays(uid=None):
        now = time.time()
        for key in list(replays):
            if key[0] == uid or key[1] <= now:
                del replays[key]

    def authorize_weekly(project, token, header, write_access):
        return authorize(project, token, header, write_access, weekly=True)

    mount_preferences(app, base, profile, authorize_weekly, writer, session, csrf)
    mount_monitor(app, base, profile, authorize_weekly, writer, session, csrf)
    mount_journal(app, base, profile, authorize_weekly, writer, session, csrf, preview_slot)
    mount_followup(app, base, profile, authorize_weekly, session, csrf, preview_slot)
    mount_weekly(app, base, profile, authorize_weekly, session, csrf, preview_slot)

    def owned(folder, owner):
        if folder.is_symlink() or not (folder / "meta").is_file():
            raise HTTPException(404)
        meta = load(folder / "meta")
        if meta["owner"] != owner or time.time() >= meta["until"]:
            raise HTTPException(404)
        return meta

    def sweep():
        # Logical expiry is synchronous. Physical removal waits for the child lock.
        discard_replays()
        for folder in root.iterdir():
            if folder in busy or folder.is_symlink() or not re.fullmatch("[a-f0-9]{32}", folder.name):
                continue
            if not (folder / "meta").is_file() or time.time() < load(folder / "meta")["until"]:
                continue
            with (folder / "lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                shutil.rmtree(folder)
                stored.pop(folder, None)

    def launch(folder):
        if folder in busy:
            return
        write(folder / "progress", dict(stage="queued", rows=0))
        busy.add(folder)

        def work():
            try:
                process(folder)
            finally:
                with guard:
                    busy.discard(folder)

        pool.submit(work)

    def status(folder):
        with guard:
            data = load(folder / "progress")
            if data["stage"] == "failed" and folder in busy:
                return dict(stage="queued", rows=0)
            if data["stage"] in ("choose", "review"):
                # Choices become actionable only after the producer
                # retires. An orphaned child can still own the file lock.
                if folder in busy:
                    return dict(stage="queued", rows=0)
                with (folder / "lock").open("a") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return dict(stage="queued", rows=0)
                    marker = "selection" if data["stage"] == "choose" else "decision"
                    if (folder / marker).exists():
                        # A crash after saving the choice requires explicit retry.
                        return dict(stage="failed", reason="interrupted")
            if data["stage"] == "ready" and data.get("basis") != BASIS:
                return dict(stage="failed", reason="basis")
            if folder not in busy and data["stage"] not in ("choose", "review", "ready", "failed"):
                with (folder / "lock").open("a") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        return data
                    return dict(stage="failed", reason="interrupted")
            return data

    @app.post(base + "/{uid}/upload/{fmt}")
    async def stage(
        project_id: UUID,
        uid: UUID,
        fmt: str,
        request: Request,
        token: str | None = session,
        header: str | None = csrf,
        prepare: bool = False,
    ):
        owner = authorize(project_id, token, header, True)
        if fmt not in ("csv", "xlsx"):
            raise HTTPException(422, "format")
        folder = root / uid.hex
        with guard:
            sweep()
            if folder.exists():
                raise HTTPException(409, "duplicate")
            if len(list(root.iterdir())) >= 8:
                raise HTTPException(413, "quota")
            stored.update(_stored_sizes(root, pending))
            folder.mkdir(mode=0o700)
            pending[folder] = 0
        length, sha = 0, hashlib.sha256()
        path = folder / ("input." + fmt)
        try:
            with path.open("xb") as stream:
                async for block in request.stream():
                    length += len(block)
                    if length > MAX_BYTES:
                        raise HTTPException(413, "limit")
                    with guard:
                        # Reserve before writing so concurrent buffered uploads
                        # cannot each spend the same remaining bytes.
                        if sum(stored.values()) + sum(pending.values()) + len(block) > MAX_SOURCE_BYTES:
                            raise HTTPException(413, "quota")
                        pending[folder] = length
                    sha.update(block)
                    stream.write(block)
            if not length or authorize(project_id, token, header, True) != owner:
                raise HTTPException(409, "changed")
            with guard:
                stored[folder] = pending.pop(folder)
                write(
                    folder / "meta",
                    dict(format=fmt, owner=owner, digest=sha.hexdigest(),
                         until=time.time() + 3600, prepare=prepare),
                )
                if fmt == "csv":
                    write(folder / "selection", [0])
                launch(folder)
        except BaseException:
            with guard:
                pending.pop(folder, None)
                if not (folder / "meta").exists():
                    path.unlink(missing_ok=True)
                    folder.rmdir()
                    stored.pop(folder, None)
            raise
        return dict(id=str(uid))

    @app.get(base)
    def recent(project_id: UUID, token: str | None = session):
        owner = authorize(project_id, token)
        jobs = []
        with guard:
            sweep()
            for f in root.iterdir():
                with suppress(HTTPException):
                    m = owned(f, owner)
                    jobs.append([m["until"], str(UUID(f.name)), m["digest"][:12], m["format"]])
        if authorize(project_id, token) != owner:
            raise HTTPException(404)
        jobs = sorted((r for r in jobs if r[0] > time.time()), reverse=True)
        return dict(ids=[x[1] for x in jobs], jobs=jobs)

    @app.get(base + "/{uid}")
    def get(project_id: UUID, uid: UUID, token: str | None = session):
        folder = root / uid.hex
        with guard:
            meta = owned(folder, authorize(project_id, token))
            data = status(folder)
        # Never take the budget lock while holding the revision lock.
        if hybrid is not None and data["stage"] == "ready":
            data = dict(data, live=hybrid.status(reader(token)))
        elif live is not None and data["stage"] == "ready":
            with boundary():
                if live.allows(profile, reader(token).user_id):
                    data = dict(data, live=live.status())
        # Session, project, or revision may have changed while waiting for the ledger.
        with guard:
            if owned(folder, authorize(project_id, token)) != meta:
                raise HTTPException(409, "changed")
        if data["stage"] == "ready":
            data = dict(data, revision=meta["digest"][:12])
        return dict(data, until=meta["until"], briefs=True)

    from .operating_routes import mount_import_check

    def raw_snapshot(uid, owner):
        # Generic analysis may not understand a stock or accounts ledger. This
        # reader independently validates the raw file, never a partial aggregate.
        folder = root / uid.hex
        with guard:
            meta = owned(folder, owner)
            if (folder in busy or status(folder)["stage"] not in ("choose", "review", "ready", "failed")
                    or meta["format"] not in ("csv", "xlsx")):
                raise HTTPException(409, "preview_busy")
            path = folder / ("input." + meta["format"])
            if path.is_symlink() or not path.is_file():
                raise HTTPException(404)
            return path, meta

    mount_import_check(app, base, profile, authorize, session, csrf, raw_snapshot, preview_slot, writer)

    def source_output(project_id, uid, token, sheet, *, cleaned, export=None, **page):
        folder = root / uid.hex

        def snapshot():
            meta = owned(folder, authorize(project_id, token))
            if meta["format"] not in ("csv", "xlsx"):
                raise HTTPException(409, "changed")
            if not cleaned:
                stage = status(folder)["stage"]
                if stage not in ("choose", "review", "ready"):
                    raise HTTPException(409, "changed")
                selected = [] if stage == "choose" else load(folder / "selection")
                return meta, stage, selected, None

            # Bind the replay to the committed report, never to client-supplied
            # filtering choices or the question currently open in the editor.
            state, result = evidence(folder, meta)
            prep = result.get("preparation")
            if (not meta.get("prepare") or not prep or result["rows"] != state["rows"]
                    or prep != dict(quality=state.get("quality"), excluded=state.get("excluded"))):
                raise HTTPException(409, "changed")
            selected = [source["index"] for source in result["sources"]]
            if sheet is not None and sheet not in selected:
                raise HTTPException(422, "selection")
            plan = dict(sources=result["sources"], excluded=prep["excluded"])
            if page.get("restrictions") is not None and result.get("replay_digest"):
                plan["replay_digest"] = result["replay_digest"]
                plan["replay_owner"] = meta["owner"]
            return meta, state["checksum"], selected, plan

        with guard:
            before = snapshot()
            meta, checksum, selected, plan = before
            key = cached = None
            if page.get("restrictions") is not None:
                discard_replays()
                key = (uid, meta["until"], meta["owner"], meta["digest"], checksum,
                       json.dumps(page["restrictions"], sort_keys=True))
                cached = replays.get(key)
                if cached is not None:
                    # A new filter should replace the prior filter, not the
                    # full catalog reused to bind each branch.
                    replays.move_to_end(key)
                    page["verify_only"] = True
        path = folder / ("input." + meta["format"])
        # Share the resource limit across previews and exports. Leave the revision
        # lock free for expiry, revocation and deletion during the worker scan.
        if not preview_slot.acquire(blocking=False):
            raise HTTPException(409, "preview_busy")
        try:
            payload = isolated_page(
                path, digest=meta["digest"], until=meta["until"], selected=selected,
                sheet=sheet, preparation=plan, export=export, **page,
            )
            with guard:
                if snapshot() != before:
                    raise HTTPException(409, "changed")
                if cached is not None:
                    if payload != b"true":
                        raise HTTPException(409, "changed")
                    payload = cached
                elif key is not None:
                    if len(replays) >= 2:
                        replays.popitem(last=False)
                    replays[key] = payload
        except Stop as exc:
            errors = {"preview_format": 422, "changed": 409, "preview_size": 413, "export_size": 413}
            if str(exc) in errors:
                raise HTTPException(errors[str(exc)], str(exc)) from None
            raise HTTPException(503, "resource") from None
        finally:
            preview_slot.release()
        headers = {"Cache-Control": "no-store"}
        media = "application/json"
        if export:
            headers["Content-Disposition"] = f'attachment; filename="Studio-cleaned.{export}"'
            headers["X-Content-Type-Options"] = "nosniff"
            media = EXPORT_TYPES[export]
        return Response(payload, media_type=media, headers=headers)

    @app.get(base + "/{uid}/preview")
    def preview(
        project_id: UUID,
        uid: UUID,
        sheet: Annotated[int | None, Query(ge=0, lt=64)] = None,
        offset: Annotated[int, Query(ge=0, lt=MAX_ROWS + 64)] = 0,
        limit: Annotated[int, Query(ge=1, le=PAGE_ROWS)] = PAGE_ROWS,
        column: Annotated[int, Query(ge=0, lt=MAX_COLS)] = 0,
        token: str | None = session,
        view: Literal["original", "cleaned"] = "original",
    ):
        return source_output(project_id, uid, token, sheet, cleaned=view == "cleaned",
                             offset=offset, limit=limit, column=column)

    @app.get(base + "/{uid}/cleaned.csv")
    def cleaned_csv(
        project_id: UUID, uid: UUID, sheet: Annotated[int, Query(ge=0, lt=64)],
        token: str | None = session,
    ):
        return source_output(project_id, uid, token, sheet, cleaned=True, export="csv")

    @app.get(base + "/{uid}/cleaned.tsv")
    def cleaned_tsv(
        project_id: UUID, uid: UUID, sheet: Annotated[int, Query(ge=0, lt=64)],
        token: str | None = session,
    ):
        return source_output(project_id, uid, token, sheet, cleaned=True, export="tsv")

    @app.get(base + "/{uid}/cleaned.xlsx")
    def cleaned_xlsx(
        project_id: UUID, uid: UUID, token: str | None = session,
        sheet: Annotated[int | None, Query(ge=0, lt=64)] = None,
    ):
        return source_output(project_id, uid, token, sheet, cleaned=True, export="xlsx")

    @app.get(base + "/{uid}/cleaned.json")
    def cleaned_json(
        project_id: UUID, uid: UUID, token: str | None = session,
        sheet: Annotated[int | None, Query(ge=0, lt=64)] = None,
    ):
        return source_output(project_id, uid, token, sheet, cleaned=True, export="json")

    @app.get(base + "/{uid}/cleaned.{fmt}.zip")
    def cleaned_archive(
        project_id: UUID, uid: UUID, fmt: Literal["csv", "tsv"], token: str | None = session,
        sheet: Annotated[int | None, Query(ge=0, lt=64)] = None,
    ):
        if sheet is not None:
            raise HTTPException(422, "selection")
        return source_output(project_id, uid, token, None, cleaned=True, export=fmt + ".zip")

    @app.post(base + "/{uid}/select")
    def select(
        project_id: UUID,
        uid: UUID,
        body: Selection,
        token: str | None = session,
        header: str | None = csrf,
    ):
        folder = root / uid.hex
        owned(folder, authorize(project_id, token, header, True))
        with guard:
            owned(folder, authorize(project_id, token, header, True))
            state = status(folder)
            if state["stage"] != "choose" or (folder / "selection").exists():
                raise HTTPException(409, "changed")
            if len(set(body.indexes)) != len(body.indexes) or not all(
                0 <= i < len(state["sheets"]) for i in body.indexes
            ):
                raise HTTPException(422, "selection")
            if "suggestions" in state:
                families = [state["suggestions"][i]["family"] for i in body.indexes]
                groups = ["sales" if k in ("list", "lines", "amount") else k
                          for k in families if k != "unknown"]
                if len(set(groups)) != len(groups):
                    raise HTTPException(422, "ambiguous")
            write(folder / "selection", body.indexes)
            launch(folder)
        return dict(started=True)

    @app.post(base + "/{uid}/prepare")
    def prepare_rows(
        project_id: UUID,
        uid: UUID,
        body: Preparation,
        token: str | None = session,
        header: str | None = csrf,
    ):
        folder = root / uid.hex
        with guard:
            meta = owned(folder, authorize(project_id, token, header, True))
            state = status(folder)
            if (not meta.get("prepare") or state["stage"] != "review"
                    or state.get("ticket") != body.ticket or (folder / "decision").exists()):
                raise HTTPException(409, "changed")
            q = state["quality"]
            if (bool(body.duplicates) != bool(q["duplicates"])
                    or bool(body.incomplete) != bool(q["incomplete"])
                    or q.get("unusable") or q["total"] <= q["incomplete"]):
                raise HTTPException(422, "selection")
            write(folder / "decision", body.model_dump())
            launch(folder)
        return dict(started=True)

    @app.post(base + "/{uid}/retry")
    def retry(project_id: UUID, uid: UUID, token: str | None = session, header: str | None = csrf):
        folder = root / uid.hex
        owned(folder, authorize(project_id, token, header, True))
        with guard:
            owned(folder, authorize(project_id, token, header, True))
            state = status(folder)
            if state["stage"] != "failed" or state.get("reason") not in RETRY_REASONS or folder in busy:
                raise HTTPException(409, "changed")
            launch(folder)
        return dict(started=True)

    def signature(uid, meta, state, entry):
        data = json.dumps([uid.hex, meta["owner"], state["checksum"], entry], sort_keys=True).encode()
        return hmac.digest(profile.signing.encode(), data, "sha256").hex()

    def evidence(folder, meta):
        state = status(folder)
        if state["stage"] != "ready":
            raise HTTPException(409, "changed")
        payload = (folder / "report").read_bytes()
        if hashlib.sha256(payload).hexdigest() != state.get("checksum"):
            raise HTTPException(409, "changed")
        result = json.loads(payload)
        if result.get("basis") != BASIS:
            raise HTTPException(409, "changed")
        if [s["index"] for s in result["sources"]] != load(folder / "selection") or result[
            "digest"
        ] != meta["digest"]:
            raise HTTPException(409, "changed")
        return state, result

    @app.post(base + "/{uid}/delete")
    def remove(project_id: UUID, uid: UUID, token: str | None = session, header: str | None = csrf):
        folder = root / uid.hex
        with guard:
            meta = owned(folder, authorize(project_id, token, header, True))
            write(folder / "meta", dict(meta, until=0))
            discard_replays(uid)
            sweep()
            return dict(pending=folder.exists())

    @app.get(base + "/{uid}/history")
    def history(project_id: UUID, uid: UUID, turn: str | None = None, token: str | None = session):
        folder = root / uid.hex
        with guard:
            meta = owned(folder, authorize(project_id, token))
            state, _ = evidence(folder, meta)
            path = folder / "turns"
            turns = load(path) if path.is_file() else {}
            if turn and turn not in turns:
                raise HTTPException(404)
            if any(signature(uid, meta, state, v) != k for k, v in turns.items()):
                raise HTTPException(409, "changed")
            selected = turn or next(reversed(turns), None)
            reply = (
                None
                if not selected
                else dict(
                    history_view(turns[selected]["report"]),
                    turn=selected,
                    revision=meta["digest"][:12],
                    until=meta["until"],
                )
            )
            owned(folder, authorize(project_id, token))
            if hybrid is not None or ((reply or {}).get("planning") or {}).get("provider") == "deepseek":
                reply = public_report(reply)
            return dict(turns=[[k, v["text"]] for k, v in turns.items()], reply=reply)

    @app.post(base + "/{uid}/presentation")
    def presentation(
        project_id: UUID,
        uid: UUID,
        body: Snapshot,
        token: str | None = session,
        header: str | None = csrf,
    ):
        from .slides import export, snapshots

        folder = root / uid.hex
        with guard:
            meta = owned(folder, authorize(project_id, token, header, True))
            state, _ = evidence(folder, meta)
            path = folder / "turns"
            turns = load(path) if path.is_file() else {}
            if list(turns) != body.keys or any(
                signature(uid, meta, state, v) != k for k, v in turns.items()
            ):
                raise HTTPException(409, "changed")
        try:
            deck = export(snapshots(turns), meta["digest"][:12])
        except Stop:
            raise HTTPException(422, "format") from None
        with guard:
            owned(folder, authorize(project_id, token, header, True))
        return dict(payload=base64.b64encode(deck).decode("ascii"), until=meta["until"])

    @app.post(base + "/{uid}/ask")
    def ask(
        project_id: UUID,
        uid: UUID,
        body: Question,
        token: str | None = session,
        header: str | None = csrf,
    ):
        # Reuse one request-local socket for repeated authorization checks.
        # Each checkout still verifies the binding and each transaction is fresh.
        # No connection is shared between concurrent requests or accounts.
        read = getattr(profile, "report_read", nullcontext) if hybrid is not None else nullcontext
        with read():
            return analyze_turn(project_id, uid, body, token, header)

    def analyze_turn(project_id, uid, body, token, header):
        folder = root / uid.hex
        with guard:
            meta = owned(folder, authorize(project_id, token, header, True, paid=body.live))
            if hybrid is not None:
                guard_question(body.text)
            if (not body.live or hybrid is None) and (body.funding or body.access_version):
                raise HTTPException(409, "live_changed")
            if body.local_review and (body.live or not body.previous or hybrid is None):
                raise HTTPException(422, "live_context")
            state, result = evidence(folder, meta)
            history = folder / "turns"
            turns = load(history) if history.is_file() else {}
            if body.live or body.local_review:
                if body.previous is not None and hybrid is None:
                    raise HTTPException(422, "live_scope")
                if len(turns) >= 128:
                    raise HTTPException(413, "quota")
            previous = root_report = None
            parent = None
            if body.previous:
                parent = turns.get(body.previous)
                if not parent or signature(uid, meta, state, parent) != body.previous:
                    raise HTTPException(409, "changed")
                local_parent = (parent["report"].get("focus") or {}).get("local") is True
                guide_parent = is_guidance(parent["report"])
                if body.live and (local_parent or (parent["report"].get("topic") != "comparison" and not guide_parent)):
                    raise HTTPException(422, "live_context")
                # The legacy independent calculator cannot inherit scoped comparisons.
                if not (body.live or body.local_review or local_parent) and parent["report"].get("topic") == "comparison":
                    raise HTTPException(422, "live_context")
                previous = parent["context"]
                if needs_review(previous):
                    raise HTTPException(409, "changed")
                if "brief" in previous:
                    # Recover only the signed ancestor on this exact branch. Never
                    # substitute the latest turn or trust a context from the client.
                    cursor = parent
                    for _ in range(len(turns)):
                        key = cursor["previous"]
                        cursor = turns.get(key)
                        if not cursor or signature(uid, meta, state, cursor) != key:
                            raise HTTPException(409, "changed")
                        if "brief" not in cursor["context"]:
                            if (cursor["context"] != previous["brief"]
                                    or not cursor["report"].get("sections")):
                                raise HTTPException(409, "changed")
                            root_report = cursor["report"]
                            break
                    else:
                        raise HTTPException(409, "changed")
        def confirm_revision():
            with guard:
                fresh = owned(folder, authorize(project_id, token, header, True, paid=body.live))
                if fresh != meta or evidence(folder, fresh)[0]["checksum"] != state["checksum"]:
                    raise HTTPException(409, "changed")

                if parent is not None and (body.live or body.local_review or local_parent or guide_parent):
                    saved = load(history) if history.is_file() else {}
                    if saved.get(body.previous) != parent or signature(uid, meta, state, parent) != body.previous:
                        raise HTTPException(409, "changed")

        def rescope(filters):
            # Never hold the revision lock during a large read. Use the same worker
            # bounds and readiness checks as a cleaned preview. This option has no URL.
            confirm_revision()
            try:
                response = source_output(project_id, uid, token, None, cleaned=True, restrictions=filters)
            except HTTPException as exc:
                if exc.detail == "preview_busy":
                    raise Stop("live_busy") from None
                if exc.status_code == 422:
                    raise Stop("live_filter") from None
                raise
            confirm_revision()
            return json.loads(response.body)

        try:
            check_basis(result, body.text)
            if meta.get("prepare") and oversized_items(result):
                # Older imports only saved the first ten products. Restoring
                # the missing candidates must not change the report checksum
                # that authenticates existing history, branches and decks.
                from .decision_scope import restore_items

                result = restore_items(result, rescope({}))
            binding = signature(uid, meta, state, dict(
                scope="table-scope-v1", parent=body.previous, source=meta["digest"], until=meta["until"]
            ))
            if body.local_review:
                from .decision import local_review
                report = local_review(result, body.text, parent["report"], rescope)
            elif body.live and hybrid is not None:
                principal = writer(token, header)
                report = hybrid.ask(principal, body.access_version, body.funding,
                                    result, body.text, binding, confirm_revision,
                                    prior_report=parent["report"] if parent else None, rescope=rescope)
            elif body.live:
                report = live.ask(result, body.text, binding, confirm_revision)
            else:
                report = investigate_brief(result, body.text, previous,
                                       planner=planner, revision=binding, recheck=confirm_revision,
                                       prior_report=parent["report"] if body.previous else None,
                                       root_report=root_report, rescope=rescope)
        except Stop as exc:
            if str(exc) == "changed":
                raise HTTPException(409, "changed") from None
            if str(exc) in ("incomplete_cost", "refund_basis", "order_grain", "order_fee_basis", "charge_basis"):
                raise HTTPException(422, str(exc)) from None
            if str(exc) == "live_busy" or (body.live and str(exc) == "site_quota"):
                raise HTTPException(429, str(exc)) from None
            if body.live and str(exc) in ("live_key", "live_provider"):
                code = "live_key" if body.funding == "byok" and str(exc) == "live_key" else "live_provider"
                raise HTTPException(422, code) from None
            if str(exc) in (
                    "live_plan", "live_fields", "live_scope", "live_limit", "live_groups",
                    "live_context", "live_metric", "live_filter", "live_ambiguous",
                    "live_specialist", "live_forecast", "live_method"):
                raise HTTPException(422, str(exc)) from None
            if str(exc) in ("planner_review", "planner_quota", "live_off", "live_review", "live_quota"):
                raise HTTPException(503,str(exc)) from None
            if str(exc) == 'quota':
                raise HTTPException(413, 'quota') from None
            raise HTTPException(422, "clarify") from None
        owned(folder, authorize(project_id, token, header, True, paid=body.live))
        entry = dict(text=body.text, previous=body.previous, context=report["context"], report=report)
        key = signature(uid, meta, state, entry)
        with guard:
            if "planning" in report or (report.get("focus") or {}).get("local") or is_guidance(report):
                confirm_revision()
            else:
                owned(folder, authorize(project_id, token, header, True, paid=body.live))
            turns = load(history) if history.is_file() else {}
            if key not in turns:
                if len(turns) >= 128:
                    raise HTTPException(413, "quota")
                turns[key] = entry
                if len(json.dumps(turns, ensure_ascii=False).encode()) > 8 * 1024**2:
                    raise HTTPException(413, "quota")
                write(history, turns)
        reply = dict(report, turn=key, revision=meta["digest"][:12], until=meta["until"])
        if hybrid is not None:
            reply = public_report(reply)
            if body.live:
                reply["live"] = hybrid.status(reader(token))
        elif body.live:
            reply["live"] = live.status()
        with guard:
            if owned(folder, authorize(project_id, token, header, True, paid=body.live)) != meta:
                raise HTTPException(409, "changed")
        return reply
