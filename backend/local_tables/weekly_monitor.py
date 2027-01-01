"""Project-scoped weekly jobs for the disposable, synthetic Studio only.

No external scheduler, browser session, model or contact address is required.
A committed project opt-in authorizes only a fixed synthetic source. The weekly
run and the inbox are one transaction, including across repeated wake-ups.
"""

from copy import deepcopy
from datetime import datetime, timedelta
from hashlib import sha256
import hmac
import logging
import re
import threading
import time
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
import psycopg
from psycopg.types.json import Jsonb

from backend.authorization.service import _project_write_lock_key
from . import weekly_feed as feed, weekly_actions, weekly_mail, weekly_store
from .weekly import RULE, ZONES
from .weekly_routes import sign

TTL = 28 * 86400
POLL = 30
MAX_MESSAGES = 32
MAX_REPORTS = 6
MODES = ("manual", "postgres")
ISSUES = ("incomplete", "stale", "unavailable")
LOG = logging.getLogger(__name__)


def provision(conn):
    conn.execute("""
        CREATE TABLE product_facade.weekly_monitor (
            project_id uuid PRIMARY KEY, owner_user_id uuid NOT NULL,
            binding text NOT NULL, version text NOT NULL,
            expires bigint NOT NULL, next_at bigint,
            data jsonb NOT NULL CHECK (jsonb_typeof(data)='object'),
            signature text NOT NULL,
            FOREIGN KEY (project_id, owner_user_id)
                REFERENCES product_auth.project_owners(project_id, owner_user_id) ON DELETE CASCADE
        )
    """)
    conn.execute("REVOKE ALL ON product_facade.weekly_monitor FROM PUBLIC")
    conn.execute("CREATE INDEX ON product_facade.weekly_monitor (next_at)")
    conn.execute("CREATE INDEX ON product_facade.weekly_monitor (expires)")


def _require(ok, status=422):
    if not ok:
        raise HTTPException(status, "weekly_changed" if status == 409 else "weekly_confirm")


def validate(op, params):
    if op == "load":
        _require(params == {})
        return
    _require(op in ("save", "run", "pause", "resume", "disconnect", "read", *weekly_actions.OPS))
    v = params.get("version")
    _require(type(v) is str and (op == "save" and not v or re.fullmatch("[a-f0-9]{32}", v)))
    if op in weekly_actions.OPS:
        return weekly_actions.validate(op, params)
    if op == "save":
        _require(set(params) - {"weekday", "mail"} == {"version", "mode", "time", "zone", "alerts", "confirmed"})
        day = params.get("weekday", 0)
        _require(type(day) is int and 0 <= day <= 6)
        if "mail" in params:
            weekly_mail.validate("save", params["mail"])
        _require(params["mode"] in MODES and params["zone"] in ZONES and params["confirmed"] is True
                 and type(params["alerts"]) is bool and (not params["alerts"] or params["mode"] == "postgres")
                 and type(params["time"]) is str
                 and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", params["time"]))
    else:
        _require(set(params) == {"version"})


def scheduled_at(day, zone, clock):
    # Build each date from its local wall time. fold=0 selects the first
    # repeated time and shifts a missing time by the DST gap on that day only.
    hour, minute = map(int, clock.split(":"))
    local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=ZoneInfo(zone), fold=0)
    return int(local.timestamp())


def _next_weekday(now, zone, clock, weekday):
    today = datetime.fromtimestamp(now, ZoneInfo(zone)).date()
    day = today + timedelta(days=(weekday - today.weekday()) % 7)
    due = scheduled_at(day, zone, clock)
    return due if due > now else scheduled_at(day + timedelta(days=7), zone, clock)


def next_monday(now, zone, clock):
    """Original Monday default, also used by legacy signed schedules."""
    return _next_weekday(now, zone, clock, 0)


def _next_run(doc, now):
    zone, clock, day = doc["zone"], doc["time"], doc["weekday"]
    due = _next_weekday(now, zone, clock, day) if day else next_monday(now, zone, clock)
    # A later time/day or pause/resume may not authorize a second automatic
    # read for the same report week. Explicit manual runs remain available.
    if doc.get("lastScheduledEnd") == closed_sunday(due, zone).isoformat():
        due = _next_weekday(due, zone, clock, day)
    return due if due < doc["expires"] else None


def _latest_due(doc, now):
    # Polling may cross a local Monday boundary or miss several weeks. Use
    # the last elapsed appointment, never the next one or the poll's date.
    due = doc["nextAt"]
    if not due or due > now:
        return now
    zone, clock, weekday = doc["zone"], doc["time"], doc["weekday"]
    today = datetime.fromtimestamp(now, ZoneInfo(zone)).date()
    day = today - timedelta(days=(today.weekday() - weekday) % 7)
    last = scheduled_at(day, zone, clock)
    if last > now:
        last = scheduled_at(day - timedelta(days=7), zone, clock)
    return max(due, last)


def closed_sunday(now, zone):
    day = datetime.fromtimestamp(now, ZoneInfo(zone)).date()
    return day - timedelta(days=day.weekday()+1)


def empty():
    return dict(version="", status="off", enabled=False, weekday=0, time="09:00", zone="Australia/Melbourne",
                mode="manual", alerts=False, nextAt=None, expires=None, lastRead=None,
                reports=[], messages=[], lastIssue=None)


def _message(doc, kind, end, now):
    items = doc["messages"]
    if any(m["kind"] == kind and m["end"] == end for m in items):
        return
    items.insert(0, dict(id=uuid4().hex, kind=kind, end=end, at=now, read=False))
    del items[MAX_MESSAGES:]


def _risks(report):
    return {f["product"] for f in report["findings"] if f["kind"] == "risk"}


def _run(doc, now, source, end):
    key = end.isoformat()
    if doc["mode"] == "manual":
        _message(doc, "reminder", key, now)
        return
    try:
        report = source(end).copy()
        if report["end"] != key or report["start"] != (end - timedelta(days=13)).isoformat():
            raise feed.FeedError("stale")
        if report["rule"] != RULE or report["currency"] != "AUD":
            raise feed.FeedError("incomplete")
    except feed.FeedError as exc:
        code = str(exc)
        doc["lastIssue"] = code if code in ISSUES else "unavailable"
        _message(doc, doc["lastIssue"], key, now)
        weekly_actions.review(doc, key, {}, now, _message)
        return
    reports = doc["reports"]
    prior = reports[0] if reports else None
    if prior and prior["end"] > key:
        doc["lastIssue"] = "stale"
        _message(doc, "stale", key, now)
        return
    weekly_actions.check_baselines(doc, report)
    weekly_actions.review(doc, key, report.pop("reviewEvidence", {}), now, _message)
    doc["lastIssue"] = None
    doc["lastRead"] = now
    # A repeated read never duplicates the weekly report. Retain a changed
    # summary as a revision and leave the original visible for review.
    if prior and report == {k: v for k, v in prior.items() if k != "at"}:
        return
    reports.insert(0, dict(report, at=now))
    del reports[MAX_REPORTS:]
    _message(doc, "report", key, now)
    if doc["alerts"]:
        # Do not infer a recovery across a missed week or a changed scope.
        previous = _risks(prior) if prior and prior["end"] in (
            key, (end - timedelta(days=7)).isoformat()) else set()
        risks = _risks(report)
        if risks - previous:
            _message(doc, "risk", key, now)
        if previous and not risks:
            _message(doc, "recovered", key, now)


def change(old, op, params, now, source):
    """Validated user operation or internal tick. Never reuse an expired grant."""
    if op == "disconnect":
        return None
    doc = deepcopy(old) if old else empty()
    doc.setdefault("weekday", 0)
    if op == "save":
        weekday = params.get("weekday", doc["weekday"])
        if doc["mode"] != params["mode"] or doc["zone"] != params["zone"]:
            # Different source or reporting calendar starts a fresh series.
            doc = empty()
        doc.update({k: params[k] for k in ("mode", "time", "zone", "alerts")})
        doc.update(weekday=weekday, status="active", enabled=True, expires=old["expires"] if old else now+TTL)
    elif op in weekly_actions.OPS:
        weekly_actions.change(doc, op, params, now, scheduled_at)
        return doc
    elif op == "read":
        for item in doc["messages"]:
            item["read"] = True
        return doc
    elif op == "pause":
        doc.update(status="paused", enabled=False, nextAt=None)
        return doc
    elif op == "resume":
        if doc["enabled"]:
            return doc
        doc.update(status="active", enabled=True)
    elif op in ("run", "tick"):
        _require(doc["enabled"], 409)
        end = closed_sunday(_latest_due(doc, now) if op == "tick" else now, doc["zone"])
        _run(doc, now, source, end)
        if op == "tick":
            doc["lastScheduledEnd"] = end.isoformat()
        if op == "run" and doc["nextAt"] and doc["nextAt"] > now:
            return doc
    else:
        raise ValueError("Unknown monitor operation")
    doc["nextAt"] = _next_run(doc, now)
    return doc


def _worker_scope(conn, project_id, owner_id):
    """Recheck the durable grant without retaining a login cookie or CSRF token."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                 (_project_write_lock_key(project_id),))
    account = conn.execute("SELECT state FROM product_auth.users WHERE user_id=%s FOR SHARE",
                           (owner_id,)).fetchone()
    if not account or account[0] != "active":
        return None
    row = conn.execute("""
        SELECT owner.authorization_version, (extract(epoch FROM p.updated_at) * 1000000)::bigint
        FROM product_facade.project_profiles p
        JOIN product_auth.project_owners owner USING (project_id, owner_user_id)
        JOIN dataset_store.projects project ON project.project_id=p.project_id
        WHERE p.project_id=%s AND p.owner_user_id=%s
          AND owner.state='active' AND project.state='active'
        FOR SHARE OF p, project, owner
    """, (project_id, owner_id)).fetchone()
    if not row:
        return None
    return sha256(f"{row[0]}/{project_id}/{owner_id}/workspace/weekly/{row[1]}".encode()).hexdigest()


def _remove(conn, ids):
    conn.execute("DELETE FROM product_facade.weekly_monitor WHERE project_id=%s AND owner_user_id=%s", ids)


def _store(conn, profile, ids, scope, new, old):
    if new is None:
        _remove(conn, ids)
        return empty()
    new["version"] = uuid4().hex
    args = (new["version"], new["expires"], new["nextAt"], Jsonb(new),
            sign(profile, "monitor-v1", scope, new))
    if old is None:
        conn.execute("""
            INSERT INTO product_facade.weekly_monitor
                (project_id,owner_user_id,binding,version,expires,next_at,data,signature)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        """, (*ids, scope, *args))
    else:
        n = conn.execute("""
            UPDATE product_facade.weekly_monitor
            SET version=%s, expires=%s, next_at=%s, data=%s, signature=%s
            WHERE project_id=%s AND owner_user_id=%s AND binding=%s AND version=%s
        """, (*args, *ids, scope, old["version"])).rowcount
        _require(n == 1, 409)
    return new


def _transact(profile, ids, op, params, *, user=None, csrf=None, binding=None, clock=None, registration=None):
    if not weekly_store.rehearsal(profile.root):
        raise HTTPException(404, "weekly_unavailable")
    job = op == "tick"
    with profile.connections() as conn, conn.transaction():
        conn.execute("SET LOCAL lock_timeout = '2s'")
        conn.execute("SET LOCAL statement_timeout = '3s'")
        if job:
            scope = _worker_scope(conn, *ids)
        else:
            scope, deadline = weekly_store._scope(conn, profile, user, ids[0], csrf)
            _require(scope == binding, 409)
        row = conn.execute("""
            SELECT binding,version,expires,next_at,data,signature FROM product_facade.weekly_monitor
            WHERE project_id=%s AND owner_user_id=%s FOR UPDATE
        """, ids).fetchone()
        now = int(time.time()) if clock is None else clock
        if row and (not scope or scope != row[0] or row[2] <= now):
            _require("mail" not in params, 409)
            _remove(conn, ids)
            return False if job else empty()
        old = row[4] if row else None
        if row:
            valid = hmac.compare_digest(sign(profile, "monitor-v1", scope, old).encode(), row[5].encode())
            _require(valid and (old["version"], old["expires"], old["nextAt"]) == row[1:4], 409)
            # Verify the original payload first. A legacy read does not rotate
            # its signature, version, grant deadline or next appointment.
            old.setdefault("weekday", 0)
        if job:
            if not old or not old["enabled"] or not old["nextAt"] or old["nextAt"] > now:
                return False
        elif op == "load":
            return old or empty()
        else:
            _require(params["version"] == (old["version"] if old else ""), 409)
        # Only the fixed bounded demo query runs while the grant is locked.
        # A second connection has a restricted source role and read-only access.
        def source(end):
            tracked = weekly_actions.due(old or {}, end.isoformat())
            return feed.fetch(profile, end, tracked=tracked) if tracked else feed.fetch(profile, end)

        new = change(old, op, params, now, source)
        if not job and not conn.execute("SELECT clock_timestamp()<%s", (deadline,)).fetchone()[0]:
            raise HTTPException(403, "weekly_changed")
        if old and int(time.time()) >= old["expires"]:
            _require("mail" not in params, 409)
            _remove(conn, ids)
            return False if job else empty()
        result = old if new == old else _store(conn, profile, ids, scope, new, old)
        if new != old:
            weekly_mail.on_schedule(conn, profile, ids, scope, old, new, now, op)
        if op == "save" and "mail" in params:
            mail_expires = weekly_mail.save_with_schedule(conn, profile, ids, scope, now, params["mail"], registration)
            # A competing writer can delay identity verification. Fail both
            # edits if a grant or the user session elapsed while waiting.
            _require(time.time() < min(mail_expires, result["expires"]), 409)
            if not conn.execute("SELECT clock_timestamp()<%s", (deadline,)).fetchone()[0]:
                raise HTTPException(403, "weekly_changed")
        return True if job else result


def access(profile, user, project_id, binding, csrf, op, params, *, registration=None):
    validate(op, params)
    try:
        ids = (project_id, user.user_id)
        result = _transact(profile, ids, op, params, user=user, csrf=csrf, binding=binding,
                           registration=registration)
        if op in weekly_actions.OPS and not result["version"]:
            raise HTTPException(410, "weekly_expired")
        if op == "run":
            try:
                weekly_mail.dispatch(profile, ids, registration=registration)
            except (HTTPException, psycopg.Error, OSError):
                LOG.warning("Delivery deferred. Check mailbox status.")
        return result
    except (psycopg.Error, OSError):
        raise HTTPException(503, "weekly_resource") from None


def tick(profile, now=None, *, registration=None):
    """Latest closed period only. Concurrent dispatchers must recheck under lock."""
    if not weekly_store.rehearsal(profile.root):
        return 0
    when = int(time.time()) if now is None else now
    with profile.connections() as conn:
        due = conn.execute("""
            SELECT project_id,owner_user_id FROM product_facade.weekly_monitor
            WHERE expires <= %s OR next_at <= %s
            ORDER BY least(expires,next_at),project_id LIMIT 32
        """, (when, when)).fetchall()
    completed = 0
    for ids in due:
        try:
            completed += int(_transact(profile, ids, "tick", {}, clock=now))
        except (psycopg.Error, OSError, HTTPException):
            LOG.warning("Weekly job blocked. Check grant or database availability.")
    weekly_mail.tick(profile, now, registration=registration)
    return completed


def install(app, profile):
    """Start and stop with the isolated login preview, even without an open tab."""
    stop = threading.Event()
    worker = None

    def loop():
        while not stop.is_set():
            try:
                tick(profile, registration=getattr(app.state, "registration", None))
            except Exception:
                # Never put DSNs, identifiers, SQL or report values in logs.
                LOG.warning("Weekly scheduler unavailable. Will retry.")
            stop.wait(POLL)

    def startup():
        nonlocal worker
        if getattr(app.state, "weekly_examples", None) and weekly_store.rehearsal(profile.root):
            app.state.weekly_monitor = True
            stop.clear()
            worker = threading.Thread(target=loop, name="weekly-monitor", daemon=True)
            worker.start()

    def shutdown():
        stop.set()
        if worker:
            worker.join(timeout=10)

    app.router.add_event_handler("startup", startup)
    app.router.add_event_handler("shutdown", shutdown)
