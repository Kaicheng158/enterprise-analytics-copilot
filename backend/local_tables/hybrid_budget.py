"""Local-only account allowances. Only explicit provisioning can create a ledger.

A reservation is the unit of spend, including rejected and uncertain attempts.
Network work happens between two durable transactions, never inside a write lock.
"""
from contextlib import closing, contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
from threading import Lock
import sqlite3
import stat
import time
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .live_budget import _KEY, _PRICE, _binding, _private_dir, _require, _validated
from .reader import Stop


_ZONE = ZoneInfo("Australia/Melbourne")
_LIMITS = {(0, 0), (20, 50)}
_REJECTIONS = {"live_key", "live_provider"}
_POLICY = "studio-hybrid-v1"
# A Studio process serves one private ledger. Queue its short transactions
# locally so a burst does not exhaust SQLite's external-writer busy timeout.
# SQLite is still authoritative across processes. Never hold this gate over
# a provider call, an upload or a workbook scan.
_WRITER = Lock()


@contextmanager
def _writer_slot():
    if not _WRITER.acquire(timeout=8):
        raise Stop("live_busy")
    try:
        yield
    finally:
        _WRITER.release()


@contextmanager
def _transaction(path, profile, *, provision=False):
    """Open an existing private file read/write. Missing or malformed never means empty."""
    try:
        _private_dir(profile)
        if provision:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        _private_dir(path.parent)
        if provision:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            os.close(fd)
        info = path.lstat()
        _require(stat.S_ISREG(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o600
                 and info.st_uid == os.getuid() and info.st_nlink == 1, "live_off")
        uri = path.resolve(strict=True).as_uri() + "?mode=rw"
        with _writer_slot(), closing(sqlite3.connect(uri, uri=True, timeout=3, isolation_level=None)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA fullfsync=ON")
            db.execute("PRAGMA synchronous=EXTRA")
            db.execute("BEGIN IMMEDIATE")
            _require(os.path.samestat(info, path.lstat()), "live_off")
            binding = _binding(profile, info)
            if provision:
                yield db, binding
            else:
                grant, = db.execute("SELECT policy,binding,expires,daily,total,price FROM permit")
                policy, linked, expires, daily, total, price = grant
                _require(linked == binding, "live_off")
                _require(policy == _POLICY and (daily, total) in _LIMITS and price == _PRICE)
                yield db, (expires, daily, total)
            db.commit()
        if provision:
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    except (Stop, HTTPException):
        raise
    except (FileNotFoundError, FileExistsError, PermissionError):
        raise Stop("live_off") from None
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise Stop("live_busy") from None
        raise Stop("live_review") from None
    except Exception:
        raise Stop("live_review") from None


def create(path: Path, profile: Path, *, expires: int, daily: int, total: int):
    """One externally authorized grant. 0/0 is a BYOK-only installation."""
    _require(all(type(i) is int for i in (expires, daily, total))
             and (daily, total) in _LIMITS and (expires > time.time() or (total == 0 and expires == 0)),
             "live_off")
    with _transaction(path, profile, provision=True) as (db, binding):
        db.execute("""CREATE TABLE permit (
            policy TEXT NOT NULL, binding TEXT NOT NULL, expires INTEGER NOT NULL,
            daily INTEGER NOT NULL, total INTEGER NOT NULL, price INTEGER NOT NULL
        ) STRICT""")
        db.execute("INSERT INTO permit VALUES (?,?,?,?,?,?)",
                   (_POLICY, binding, expires, daily, total, _PRICE))
        db.execute("""CREATE TABLE attempts (
            personal INTEGER NOT NULL CHECK(personal IN (0,1)),
            owner TEXT NOT NULL, request TEXT NOT NULL,
            day TEXT NOT NULL, started INTEGER NOT NULL,
            state TEXT NOT NULL CHECK(state IN ('pending','ready','unknown','live_key','live_provider')),
            result TEXT, PRIMARY KEY(personal, owner, request),
            CHECK((state='ready') = (result IS NOT NULL))
        ) STRICT""")
        db.execute("CREATE INDEX usage_day ON attempts(personal, day, owner)")


class HybridBudget:
    """One verified account, independent of project, login, tab or dataset."""

    def __init__(self, path: Path, profile: Path, owner: str, *, byok=False):
        _require(type(owner) is str and _KEY.fullmatch(owner) and type(byok) is bool, "live_off")
        self.path, self.profile = path, profile
        self.owner, self.byok = owner, byok

    def _remaining(self, db, permit, now, day):
        if self.byok:
            return None
        expires, daily, total = permit
        _require(total > 0 and now < expires, "live_off")
        count, today, own = db.execute("""
            SELECT count(*),count(*) FILTER (WHERE day=?),
              count(*) FILTER (WHERE day=? AND owner=?)
            FROM attempts WHERE personal=0
        """, (day, day, self.owner)).fetchone()
        _require(count < total and today < daily, "site_quota")
        return min(max(0, 5 - own), total - count, daily - today)

    def remaining(self):
        with _transaction(self.path, self.profile) as (db, permit):
            now = int(time.time())
            return self._remaining(db, permit, now, datetime.fromtimestamp(now, _ZONE).date().isoformat())

    def run(self, key, fn, *, before=None):
        _require(type(key) is str and _KEY.fullmatch(key) and callable(fn), "live_off")
        identity = (int(self.byok), self.owner, key)
        with _transaction(self.path, self.profile) as (db, permit):
            previous = db.execute("""SELECT state,result,started FROM attempts
                  WHERE personal=? AND owner=? AND request=?""", identity).fetchone()
            if previous:
                state, payload, started = previous
                if state == "ready":
                    return _validated(json.loads(payload))
                if state in _REJECTIONS:
                    raise Stop(state)
                if state == "pending" and 0 <= time.time() - started < 60:
                    raise Stop("live_busy")
                # Stale reservations are never reclaimed or automatically sent again.
                raise Stop("live_review")
            if before is not None:
                before()
            now = int(time.time())
            day = datetime.fromtimestamp(now, _ZONE).date().isoformat()
            _require(self._remaining(db, permit, now, day) != 0, "live_quota")
            db.execute("INSERT INTO attempts VALUES (?,?,?,?,?,'pending',NULL)", (*identity, day, now))

        state, payload = "unknown", None
        try:
            result = _validated(fn())
            payload = json.dumps(result, separators=(",", ":"), allow_nan=False)
            state = "ready"
        except Stop as exc:
            if str(exc) in _REJECTIONS:
                state = str(exc)
        except Exception:
            # Never persist or expose a provider exception, credential or HTTP body.
            pass
        with _transaction(self.path, self.profile) as (db, _):
            changed = db.execute("""UPDATE attempts SET state=?,result=?
                WHERE personal=? AND owner=? AND request=? AND state='pending'""",
                                 (state, payload, *identity))
            _require(changed.rowcount == 1)
        if state != "ready":
            raise Stop(state if state in _REJECTIONS else "live_review")
        return result
