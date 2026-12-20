"""Local-only, session-bound staging. No raw or derived rows go into the project DB."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
import fcntl
import hashlib
import hmac
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from uuid import UUID

from fastapi import Cookie, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from backend.product_facade.brief_routes import boundary
from .plan import answer
from .reader import MAX_BYTES, MAX_SHEETS, Stop
from .worker import write


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    indexes: list[int] = Field(min_length=1, max_length=MAX_SHEETS)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=240)
    previous: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def process(folder):
    # The child holds this lock even if the Web process disappears.
    with (folder / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        start = time.monotonic()
        cmd = [sys.executable, "-B", "-m", "backend.local_tables.worker", str(folder)]
        with subprocess.Popen(
            cmd,
            cwd=Path(__file__).resolve().parents[2],
            pass_fds=(lock.fileno(),),
            env={"PATH": "/usr/bin:/bin", "PYTHONNOUSERSITE": "1"},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as child:
            try:
                while child.poll() is None:
                    time.sleep(0.25)
                    if child.poll() is not None:
                        break
                    sample = subprocess.run(
                        ["/bin/ps", "-o", "rss=", "-p", str(child.pid)], timeout=2, capture_output=True
                    )
                    if child.poll() is not None:
                        break
                    if (
                        sample.returncode
                        or int(sample.stdout) > 768 * 1024
                        or time.monotonic() - start > 240
                    ):
                        child.kill()
                        break
            finally:
                if child.poll() is None:
                    child.kill()
                if child.wait() != 0:
                    write(folder / "progress", dict(stage="failed", reason="resource"))


def mount(app, ds, cookie, reader, writer, profile):
    root = profile.root / "tables"
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_mode & 0o077:
        raise ValueError("Private workspace required")
    pool = ThreadPoolExecutor(1)
    busy, guard = set(), threading.RLock()
    app.router.add_event_handler("shutdown", pool.shutdown)
    base = "/product-api/v2/projects/{project_id}/tables"
    session = Cookie(default=None, alias=cookie)
    csrf = Header(default=None, alias="X-CSRF-Token")

    def authorize(project, token, header=None, write_access=False):
        with boundary():
            user = writer(token, header) if write_access else reader(token)
            access = ds.get_project(user, project)
            return hashlib.sha256(
                f"{access.authorization_version}/{project}/{user.user_id}/{user.session_id}".encode()
            ).hexdigest()

    def owned(folder, owner):
        if not (folder / "meta").is_file():
            raise HTTPException(404)
        meta = load(folder / "meta")
        if meta["owner"] != owner or time.time() >= meta["until"]:
            raise HTTPException(404)
        return meta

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
            if folder not in busy and data["stage"] not in ("choose", "ready", "failed"):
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
    ):
        owner = authorize(project_id, token, header, True)
        if fmt not in ("csv", "xlsx"):
            raise HTTPException(422, "format")
        folder = root / uid.hex
        with guard:
            if folder.exists():
                raise HTTPException(409, "duplicate")
            if len(list(root.iterdir())) >= 8:
                raise HTTPException(413, "quota")
            folder.mkdir(mode=0o700)
        length, sha = 0, hashlib.sha256()
        path = folder / ("input." + fmt)
        try:
            with path.open("xb") as stream:
                async for block in request.stream():
                    length += len(block)
                    if length > MAX_BYTES:
                        raise HTTPException(413, "limit")
                    sha.update(block)
                    stream.write(block)
            if not length or authorize(project_id, token, header, True) != owner:
                raise HTTPException(409, "changed")
            with guard:
                write(
                    folder / "meta",
                    dict(format=fmt, owner=owner, digest=sha.hexdigest(), until=time.time() + 3600),
                )
                if fmt == "csv":
                    write(folder / "selection", [0])
                launch(folder)
        except BaseException:
            if not (folder / "meta").exists():
                path.unlink(missing_ok=True)
                folder.rmdir()
            raise
        return dict(id=str(uid))

    @app.get(base)
    def recent(project_id: UUID, token: str | None = session):
        owner = authorize(project_id, token)
        jobs = []
        with guard:
            for f in root.iterdir():
                with suppress(HTTPException):
                    m = owned(f, owner)
                    jobs.append([m["until"], str(UUID(f.name))])
        authorize(project_id, token)
        return dict(ids=[x[1] for x in sorted(jobs, reverse=True)])

    @app.get(base + "/{uid}")
    def get(project_id: UUID, uid: UUID, token: str | None = session):
        folder = root / uid.hex
        owned(folder, authorize(project_id, token))
        data = status(folder)
        owned(folder, authorize(project_id, token))
        return data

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
            state = status(folder)
            if state["stage"] != "choose" or (folder / "selection").exists():
                raise HTTPException(409, "changed")
            if len(set(body.indexes)) != len(body.indexes) or not all(
                0 <= i < len(state["sheets"]) for i in body.indexes
            ):
                raise HTTPException(422, "selection")
            write(folder / "selection", body.indexes)
            launch(folder)
        return dict(started=True)

    @app.post(base + "/{uid}/retry")
    def retry(project_id: UUID, uid: UUID, token: str | None = session, header: str | None = csrf):
        folder = root / uid.hex
        owned(folder, authorize(project_id, token, header, True))
        with guard:
            if status(folder).get("reason") not in ("resource", "interrupted") or folder in busy:
                raise HTTPException(409, "changed")
            launch(folder)
        return dict(started=True)

    @app.post(base + "/{uid}/ask")
    def ask(
        project_id: UUID,
        uid: UUID,
        body: Question,
        token: str | None = session,
        header: str | None = csrf,
    ):
        folder = root / uid.hex
        meta = owned(folder, authorize(project_id, token, header, True))
        state = status(folder)
        if state["stage"] != "ready":
            raise HTTPException(409, "changed")
        payload = (folder / "report").read_bytes()
        if hashlib.sha256(payload).hexdigest() != state.get("checksum"):
            raise HTTPException(409, "changed")
        result = json.loads(payload)
        if [s["index"] for s in result["sources"]] != load(folder / "selection"):
            raise HTTPException(409, "changed")
        if result["digest"] != meta["digest"]:
            raise HTTPException(409, "changed")

        def signature(entry):
            data = json.dumps(
                [uid.hex, meta["owner"], state["checksum"], entry], sort_keys=True
            ).encode()
            return hmac.digest(profile.signing.encode(), data, "sha256").hex()

        with guard:
            history = folder / "turns"
            turns = load(history) if history.is_file() else {}
            previous = None
            if body.previous:
                parent = turns.get(body.previous)
                if not parent or signature(parent) != body.previous:
                    raise HTTPException(409, "changed")
                previous = parent["context"]
        try:
            report = answer(result, body.text, previous)
        except Stop:
            raise HTTPException(422, "clarify") from None
        owned(folder, authorize(project_id, token, header, True))
        entry = dict(text=body.text, previous=body.previous, context=report["context"])
        key = signature(entry)
        with guard:
            turns = load(history) if history.is_file() else {}
            if key not in turns:
                if len(turns) >= 128:
                    raise HTTPException(413, "quota")
                turns[key] = entry
                write(history, turns)
        owned(folder, authorize(project_id, token, header, True))
        return dict(report, turn=key, revision=meta["digest"][:12], until=meta["until"])
