"""Opt-in project mail. Delivery targets are resolved from verified accounts in Studio.

Consent, inbox, and a small durable outbox are signed as one bounded value.
Schedule changes and their mail intents commit together. Before SMTP a claim
is committed, then access and the precise source event are checked once more.
"""
from copy import deepcopy
from datetime import date, timedelta
from email import policy
from email.parser import BytesParser
import hmac
import logging
import re
import secrets
import time
from uuid import uuid4

from fastapi import HTTPException
import psycopg
from psycopg.types.json import Jsonb

from . import weekly_feed as feed, weekly_store
from .weekly_routes import sign

LOG = logging.getLogger(__name__)
PREFS = ("reports", "alerts", "reminders", "details")
KINDS = {"report": "reports", "risk": "alerts", "recovered": "alerts", "reminder": "reminders",
         "incomplete": "reminders", "stale": "reminders", "unavailable": "reminders"}
SHAPES = {"load": (), "issue": ("version", "lang"), "verify": ("version", "code"),
          "save": ("version", "lang", *PREFS), "sample": ("version", "lang"),
          "disconnect": ("version",)}
CHALLENGE = 600
COOLDOWN = 60
ATTEMPTS = 5
LOCKOUT = 900
RETRY_AFTER = (60, 300)
CLAIM_LIMIT = 90
MAX_INBOX = 10
MAX_QUEUE = 8


def provision(conn):
    conn.execute("""
        CREATE TABLE product_facade.weekly_mail (
            project_id uuid PRIMARY KEY, owner_user_id uuid NOT NULL,
            binding text NOT NULL, expires bigint NOT NULL, wake_at bigint NOT NULL,
            data jsonb NOT NULL CHECK (jsonb_typeof(data)='object'), signature text NOT NULL,
            FOREIGN KEY (project_id, owner_user_id)
                REFERENCES product_auth.project_owners(project_id, owner_user_id) ON DELETE CASCADE
        )
    """)
    conn.execute("REVOKE ALL ON product_facade.weekly_mail FROM PUBLIC")
    conn.execute("CREATE INDEX ON product_facade.weekly_mail (wake_at)")


def require(ok, code=422):
    if not ok:
        raise HTTPException(code, {409: "weekly_changed", 410: "mail_expired",
                                   429: "mail_wait"}.get(code, "mail_invalid"))


def validate(op, params):
    require(op in SHAPES and type(params) is dict and set(params) == set(SHAPES[op]))
    if op == "load":
        return
    version = params["version"]
    require(type(version) is str and (op == "issue" and version == "" or re.fullmatch("[a-f0-9]{32}", version)))
    if "lang" in params:
        require(params["lang"] in ("zh", "en"))
    if op == "save":
        require(all(type(params[k]) is bool for k in PREFS))
    if op == "verify":
        require(type(params["code"]) is str and re.fullmatch("[0-9]{6}", params["code"]))


def empty():
    return dict(version="", verified=False, expires=None, codeExpires=None, resendAt=None,
                blockedUntil=None, failures=0, nonce="", lang="", messages=[], queue=[],
                delivery="idle", sampleAt=0, **dict.fromkeys(PREFS, False))


def address(profile, scope):
    return "studio-" + sign(profile, "mailbox-v1", scope)[:16] + "@example.invalid"


def _code(profile, scope, nonce):
    # No reusable login credential, and no plaintext code in the queue.
    return f"{int(sign(profile, 'mail-code-v1', scope, nonce), 16) % 1000000:06}"


def _expire_code(doc):
    doc.update(nonce="", codeExpires=None)
    for key in ("queue", "messages"):
        doc[key] = [x for x in doc[key] if x["kind"] != "verify"]


def _wake(doc):
    return min(doc["expires"], doc["codeExpires"] or doc["expires"],
               *(x["due"] for x in doc["queue"]))


def _read(conn, profile, ids, scope, now):
    row = conn.execute("""
        SELECT binding,expires,wake_at,data,signature FROM product_facade.weekly_mail
        WHERE project_id=%s AND owner_user_id=%s FOR UPDATE
    """, ids).fetchone()
    if not row:
        return None
    if not scope or row[0] != scope or row[1] <= now:
        _delete(conn, ids)
        return None
    doc = row[3]
    require(hmac.compare_digest(sign(profile, "weekly-mail-v1", scope, doc).encode(), row[4].encode())
            and (doc["expires"], _wake(doc)) == row[1:3], 409)
    if doc["codeExpires"] and doc["codeExpires"] <= now:
        _expire_code(doc)
        doc["delivery"] = "idle"
        _write(conn, profile, ids, scope, doc)
    return doc


def _delete(conn, ids):
    conn.execute("DELETE FROM product_facade.weekly_mail WHERE project_id=%s AND owner_user_id=%s", ids)


def _write(conn, profile, ids, scope, doc):
    # All writers hold the same advisory project lock as the weekly schedule.
    conn.execute("""
        INSERT INTO product_facade.weekly_mail
            (project_id, owner_user_id, binding, expires, wake_at, data, signature)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (project_id) DO UPDATE SET expires=EXCLUDED.expires, wake_at=EXCLUDED.wake_at,
             data=EXCLUDED.data, signature=EXCLUDED.signature
        WHERE weekly_mail.binding=EXCLUDED.binding AND weekly_mail.owner_user_id=EXCLUDED.owner_user_id
    """, (*ids, scope, doc["expires"], _wake(doc), Jsonb(doc), sign(profile, "weekly-mail-v1", scope, doc)))


def _schedule(conn, profile, ids, scope, now):
    row = conn.execute("""
        SELECT binding,expires,data,signature FROM product_facade.weekly_monitor
        WHERE project_id=%s AND owner_user_id=%s
    """, ids).fetchone()
    if not row or row[0] != scope or row[1] <= now:
        return None
    doc = row[2]
    require(hmac.compare_digest(sign(profile, "monitor-v1", scope, doc).encode(), row[3].encode())
            and doc["expires"] == row[1], 409)
    return doc


def _public(profile, scope, doc, schedule, now):
    state = {k: doc[k] for k in ("version", "verified", "expires", "codeExpires", "resendAt", "blockedUntil",
                                  "lang", "messages", "delivery", *PREFS)}
    state.update(address=address(profile, scope), pending=bool(doc["nonce"] and doc["codeExpires"] > now),
                 schedule=(schedule["mode"] if schedule["enabled"] else "paused") if schedule else "off",
                 scheduleAlerts=bool(schedule and schedule["alerts"]))
    if doc["queue"]:
        state["delivery"] = "queued"
    return state


def enqueue(doc, kind, now, *, event=None, alert=False, lang=None):
    if len(doc["queue"]) >= MAX_QUEUE:
        doc["delivery"] = "failed"
        return
    doc["queue"].append(dict(id=uuid4().hex, kind=kind, due=now, tries=0, sending=False,
                             event=event, alert=alert, lang=lang or doc["lang"]))
    doc["delivery"] = "queued"


def edit(profile, scope, doc, op, params, now):
    """Return a status to commit failed verification attempts before responding."""
    require(params["version"] == doc["version"], 409)
    if op == "disconnect":
        return 200
    if op in ("issue", "verify"):
        require(not doc["verified"], 409)
        require((doc["blockedUntil"] or 0) <= now, 429)
        if op == "issue":
            require((doc["resendAt"] or 0) <= now, 429)
            _expire_code(doc)
            doc.update(expires=doc["expires"] or now + weekly_store.TTL, nonce=secrets.token_hex(24),
                       codeExpires=now+CHALLENGE, resendAt=now+COOLDOWN, blockedUntil=None, lang=params["lang"])
            enqueue(doc, "verify", now)
        else:
            require(doc["nonce"] and doc["codeExpires"] > now, 410)
            if not hmac.compare_digest(_code(profile, scope, doc["nonce"]), params["code"]):
                doc["failures"] += 1
                if doc["failures"] >= ATTEMPTS:
                    _expire_code(doc)
                    doc.update(blockedUntil=now+LOCKOUT, failures=0, delivery="idle")
                    return 429
                return 422
            _expire_code(doc)
            doc.update(verified=True, failures=0, resendAt=None, delivery="idle")
    else:
        require(doc["verified"], 409)
        if op == "save":
            if any(doc[k] != params[k] for k in (*PREFS, "lang")):
                # Narrowing permissions or changing language cancels stale work.
                doc.update({k: params[k] for k in (*PREFS, "lang")})
                doc.update(queue=[], delivery="idle")
        elif op == "sample":
            require(now >= doc["sampleAt"]+15, 429)
            doc["sampleAt"] = now
            enqueue(doc, "sample", now, lang=params["lang"])
    doc["version"] = uuid4().hex
    return 200


def _events(doc, old, new, now):
    prior = {m["id"] for m in old["messages"]}
    added = {m["kind"]: m for m in new["messages"] if m["id"] not in prior}
    combine = "report" in added and "risk" in added and doc["reports"] and doc["alerts"]
    for kind, message in added.items():
        if kind == "review":  # Action reviews are strictly in-app, even for verified recipients.
            continue
        if not doc[KINDS[kind]] or kind == "risk" and combine:
            continue
        enqueue(doc, kind, now, event=message["id"], alert=combine and kind == "report")


def on_schedule(conn, profile, ids, scope, old, new, now, op):
    """Called inside the transaction that generates/deduplicates inbox events."""
    if not old or op not in ("pause", "disconnect", "save", "run", "tick"):
        return
    doc = _read(conn, profile, ids, scope, now)
    if not doc or not doc["verified"]:
        return
    before = deepcopy(doc["queue"])
    initial_count = len(doc["messages"])
    if op in ("pause", "disconnect", "save"):
        doc["queue"] = [x for x in before if not x["event"]]
        if not new or (old["mode"], old["zone"]) != (new["mode"], new["zone"]):
            doc["messages"] = [x for x in doc["messages"] if x["kind"] == "sample"]
        if (before or not doc["messages"]) and not doc["queue"]:
            doc["delivery"] = "idle"
    elif op in ("run", "tick") and new and new["enabled"]:
        _events(doc, old, new, now)
    if doc["queue"] != before or initial_count != len(doc["messages"]):
        _write(conn, profile, ids, scope, doc)


def sample_report():
    """Built-in public example only. No implied grant to read a project's data."""
    end = date(2026, 12, 20)
    days = list(feed._samples(end))
    rows = []
    for product in feed.PRODUCTS:
        for current in (False, True):
            last = end if current else end - timedelta(days=7)
            group = [r for r in days if r[1] == product and last-timedelta(days=6) <= r[0] <= last]
            rows.append((product, current, last, len(group), len({r[0] for r in group}), True,
                         sum(r[2] for r in group), sum(r[3] for r in group), sum(r[3]-r[4]-r[5] for r in group)))
    return feed._report(rows, end)


def _content(profile, scope, doc, job, schedule):
    from .weekly_mail_render import render

    lang, kind = job["lang"], job["kind"]
    if kind == "verify":
        if doc["verified"] or not doc["nonce"]:
            return None
        return render("verify", lang=lang, code=_code(profile, scope, doc["nonce"]))
    if not doc["verified"]:
        return None
    if kind == "sample":
        report = sample_report()
        return render("report", lang=lang, end=report["end"], sample=True,
                      report=report if doc["details"] else None, alert=True)
    if not doc[KINDS[kind]] or not schedule or not schedule["enabled"]:
        return None
    event = next((m for m in schedule["messages"] if m["id"] == job["event"] and m["kind"] == kind), None)
    if not event or ((kind in ("risk", "recovered") or job["alert"]) and not schedule["alerts"]):
        return None
    report = None
    loss = False
    if kind in ("report", "risk", "recovered"):
        if schedule["lastIssue"] or not schedule["reports"]:
            return None
        report = schedule["reports"][0]
        if report["end"] != event["end"]:
            return None
        loss = any(f["kind"] == "risk" for f in report["findings"])
        if kind == "risk" and not loss or kind == "recovered" and loss:
            return None
    elif kind != "reminder" and schedule["lastIssue"] != kind:
        return None
    return render(kind, lang=lang, end=event["end"], alert=job["alert"] and loss,
                  report=report if doc["details"] else None)


def _receive(profile, scope, doc, job, content, now):
    from . import weekly_smtp

    raw = weekly_smtp.send(address(profile, scope), job["id"], *content)
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    plain, html = (msg.get_body(preferencelist=(fmt,)).get_content() for fmt in ("plain", "html"))
    doc["messages"].insert(0, dict(id=job["id"], kind=job["kind"], subject=str(msg["Subject"]),
                                   plain=plain, html=html, at=now))
    del doc["messages"][MAX_INBOX:]


def attempt(profile, scope, doc, job, schedule, now, *, provider=None, recipient=None):
    from .weekly_smtp import DeliveryError

    doc["queue"].remove(job)
    try:
        content = _content(profile, scope, doc, job, schedule)
        if not content:
            doc["delivery"] = "idle"
            return
        if provider is None:
            _receive(profile, scope, doc, job, content, now)
            doc["delivery"] = "sent"
        else:
            from . import brevo_delivery
            brevo_delivery.send(provider, recipient, job["id"], *content)
            doc["delivery"] = "accepted"
    except DeliveryError as exc:
        if exc.code == "retry" and job["tries"] <= len(RETRY_AFTER):
            job.update(sending=False, due=now+RETRY_AFTER[job["tries"]-1])
            doc["queue"].append(job)
            doc["delivery"] = "queued"
        else:
            doc["delivery"] = "unknown" if exc.code == "unknown" else "failed"
    except Exception:
        # Unexpected failures after a claim cannot prove the recipient did not get it.
        doc["delivery"] = "unknown"
        LOG.warning("Mail outcome not confirmed. No automatic resend.")


def _account(conn, ids, doc, registration):
    """Old project-only test proofs can never authorize a registration-based send."""
    if not registration:
        return None
    current = registration.recipient(conn, ids[1])
    if current and (not doc or doc.get("identity") == current[1]):
        return current
    return None


def _phase(profile, ids, claim=None, clock=None, *, registration=None):
    from .weekly_monitor import _worker_scope

    with profile.connections() as conn, conn.transaction():
        conn.execute("SET LOCAL lock_timeout = '2s'")
        conn.execute("SET LOCAL statement_timeout = '3s'")
        scope = _worker_scope(conn, *ids)
        now = int(time.time()) if clock is None else clock
        doc = _read(conn, profile, ids, scope, now)
        if not doc:
            return None
        if claim is None:
            job = next((x for x in doc["queue"] if x["due"] <= now), None)
            if not job:
                return None
            if job["sending"]:
                # Process lost after commit. Never replay a potentially accepted message.
                doc["queue"].remove(job)
                doc["delivery"] = "unknown"
            else:
                job.update(sending=True, tries=job["tries"]+1, due=now+CLAIM_LIMIT)
                claim = job["id"]
        else:
            job = next((x for x in doc["queue"] if x["id"] == claim and x["sending"]), None)
            if not job:
                return None
            schedule = _schedule(conn, profile, ids, scope, now) if job["event"] else None
            if registration:
                registration = registration.route(conn, ids[1])
                current = _account(conn, ids, doc, registration)
                if not current or not doc["verified"] or job["kind"] == "verify":
                    _delete(conn, ids)
                    return None
                attempt(profile, scope, doc, job, schedule, now, provider=registration.provider,
                        recipient=current[0])
            elif "identity" in doc:
                # Missing runtime configuration must never silently switch channels.
                doc["queue"].remove(job)
                doc["delivery"] = "failed"
            else:
                attempt(profile, scope, doc, job, schedule, now)
        _write(conn, profile, ids, scope, doc)
        return claim


def dispatch(profile, ids, clock=None, *, registration=None):
    if not weekly_store.rehearsal(profile.root):
        return
    for _ in range(MAX_QUEUE):
        claim = _phase(profile, ids, clock=clock, registration=registration)
        if not claim:
            return
        _phase(profile, ids, claim, clock, registration=registration)


def tick(profile, now=None, *, registration=None):
    if not weekly_store.rehearsal(profile.root):
        return
    when = int(time.time()) if now is None else now
    with profile.connections() as conn:
        due = conn.execute("""
            SELECT project_id,owner_user_id FROM product_facade.weekly_mail
            WHERE wake_at <= %s ORDER BY wake_at, project_id LIMIT 32
        """, (when,)).fetchall()
    for ids in due:
        try:
            dispatch(profile, ids, now, registration=registration)
        except (HTTPException, OSError, psycopg.Error):
            LOG.warning("Mail blocked. Check grant or database availability.")


def _reset_verified(conn, profile, ids, scope, now, identity):
    # Persist a fresh optimistic version even after unsubscribe so an old tab
    # cannot replay its first opt-in. No address, content or subscription is kept.
    doc = empty()
    doc.update(verified=True, identity=identity, version=uuid4().hex,
               configured=False, expires=now + weekly_store.TTL)
    _write(conn, profile, ids, scope, doc)
    return doc


def _commit_edit(conn, profile, ids, scope, doc, now, registration):
    if registration and not doc["configured"]:
        doc.update(expires=now + weekly_store.TTL, configured=True)
    _write(conn, profile, ids, scope, doc)


def save_with_schedule(conn, profile, ids, scope, now, params, registration):
    """Only explicit preferences, inside the existing project lock and transaction.

    Never create or verify a mailbox here. A stale mail version, an expired
    opt-in or a changed account must roll back the schedule and its queue too.
    """
    doc = _read(conn, profile, ids, scope, now)
    require(doc and doc["verified"], 409)
    if registration:
        registration = registration.route(conn, ids[1])
        require(_account(conn, ids, doc, registration) is not None, 409)
    else:
        require("identity" not in doc, 409)
    edit(profile, scope, doc, "save", params, now)
    _commit_edit(conn, profile, ids, scope, doc, now, registration)
    return doc["expires"]


def _access(profile, user, ids, binding, csrf, op, params, registration):
    with profile.connections() as conn, conn.transaction():
        conn.execute("SET LOCAL lock_timeout = '2s'")
        conn.execute("SET LOCAL statement_timeout = '3s'")
        scope, deadline = weekly_store._scope(conn, profile, user, ids[0], csrf)
        require(scope == binding, 409)
        now = int(time.time())
        doc = _read(conn, profile, ids, scope, now)
        if registration:
            require(op not in ("issue", "verify"), 409)
            runtime = registration
            registration = registration.route(conn, ids[1])
            current = _account(conn, ids, doc, registration)
            require(current is not None, 409)
            if not doc:
                doc = _reset_verified(conn, profile, ids, scope, now, current[1])
        else:
            doc = doc or empty()
            require("identity" not in doc, 409)
        schedule = _schedule(conn, profile, ids, scope, now)
        status = 200
        if op != "load":
            status = edit(profile, scope, doc, op, params, now)
            if op == "disconnect":
                _delete(conn, ids)
                doc = _reset_verified(conn, profile, ids, scope, now, current[1]) if registration else empty()
            else:
                _commit_edit(conn, profile, ids, scope, doc, now, registration)
        require(conn.execute("SELECT clock_timestamp()<%s", (deadline,)).fetchone()[0], 403)
        state = _public(profile, scope, doc, schedule, now)
        if registration:
            state.update(channel=registration.channel, address=current[0])
            if runtime is not registration:
                from backend.auth.owner_mail import pending
                challenge = pending(conn, runtime, ids[0], ids[1], current[0])
                if challenge:
                    state["ownerChallenge"] = challenge
            if registration.provider and current[0] != user.account:
                state["notificationOnly"] = True
            if not doc["configured"]:
                state["expires"] = None
            if registration.provider is not None:
                state["messages"] = []
        return status, state


def access(profile, user, project, binding, csrf, op, params, *, registration=None):
    if not weekly_store.rehearsal(profile.root):
        raise HTTPException(404, "weekly_unavailable")
    ids = (project, user.user_id)
    try:
        if op == "confirm-owner":
            from backend.auth.models import AuthServiceError
            from backend.auth.owner_mail import confirm_sample
            require(registration and registration.owner_delivery and type(params) is dict
                    and set(params) == {"challenge", "code"}, 422)
            try:
                confirm_sample(registration, project, params["challenge"], params["code"],
                               expected_uid=user.user_id, session=(user, binding, csrf))
            except AuthServiceError as exc:
                require(False, 429 if exc.code == "auth_verification_limited" else 422)
            op, params = "load", {}
        validate(op, params)
        status, state = _access(profile, user, ids, binding, csrf, op, params, registration)
        require(status == 200, status)
        if op in ("issue", "sample"):
            dispatch(profile, ids, registration=registration)
            _, state = _access(profile, user, ids, binding, csrf, "load", {}, registration)
        return state
    except (OSError, psycopg.Error):
        raise HTTPException(503, "weekly_resource") from None
