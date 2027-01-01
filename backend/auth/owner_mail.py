"""One explicit, operator-initiated verification for a legacy practice login.

A sample can be issued only by a local operator. No web endpoint accepts an
address. Registration challenges and notification challenges cannot be swapped.
"""
import hmac
import re
import time
from uuid import UUID

from backend.local_tables import brevo_delivery, weekly_mail, weekly_mail_render
from backend.local_tables.weekly_monitor import _worker_scope
from .signup import Registration, EXPIRY, _fail


def _target(registration, project, uid, login):
    return registration._sign("owner-sample-v1", str(project), str(uid), login, registration.provider.owner)


def pending(conn, registration, project, uid, login):
    if not registration.owner_delivery:
        return None
    row = conn.execute("""SELECT challenge FROM product_auth.signup_challenges
        WHERE target=%s AND proof<>'' AND issued>%s""",
                       (_target(registration, project, uid, login), int(time.time())-EXPIRY)).fetchone()
    return row[0] if row else None


def _check(conn, registration, project, expected_uid):
    if (type(project) is not UUID or type(registration.provider) is not brevo_delivery.BrevoConfig
            or registration.channel != "brevo"):
        _fail("restricted")
    conn.execute("SET LOCAL lock_timeout='2s'")
    row = conn.execute("""SELECT owner_user_id FROM product_auth.project_owners
                          WHERE project_id=%s AND state='active'""", (project,)).fetchone()
    if not row or (expected_uid is not None and row[0] != expected_uid):
        _fail("restricted")
    uid = row[0]
    if not _worker_scope(conn, project, uid):
        _fail("restricted")
    # Hold all existing mail rows before changing identity, in dispatch lock order.
    prefs = conn.execute("""SELECT binding,data,signature FROM product_facade.weekly_mail
                            WHERE owner_user_id=%s ORDER BY project_id FOR UPDATE""", (uid,)).fetchall()
    conn.execute("SELECT user_id FROM product_auth.mailbox_proofs WHERE user_id=%s FOR UPDATE", (uid,))
    old = Registration(registration.profile).recipient(conn, uid)
    if not old:
        _fail("restricted")
    for scope, doc, signature in prefs:
        if (not hmac.compare_digest(weekly_mail.sign(registration.profile, "weekly-mail-v1", scope, doc), signature)
                or doc.get("identity") != old[1] or any(doc[k] for k in ("reports", "alerts", "reminders"))
                or doc["queue"] or doc["messages"]):
            _fail("restricted")
    return uid, old[0], _target(registration, project, uid, old[0])


def issue_sample(registration, project_id):
    """Commit the single-use challenge before one delivery attempt. Never retry here."""
    with registration.profile.connections() as conn, conn.transaction():
        _, _, target = _check(conn, registration, project_id, None)
        challenge, code = registration._reserve(conn, target)
    content = weekly_mail_render.render("report", sample=True, alert=True,
                                        report=weekly_mail.sample_report(), lang="zh", code=code)
    brevo_delivery.send(registration.provider, registration.provider.owner, challenge, *content)
    return challenge


def confirm_sample(registration, project_id, challenge_id, code, *, expected_uid=None, session=None):
    if not (isinstance(challenge_id, str) and re.fullmatch("[0-9a-f]{32}", challenge_id)
            and isinstance(code, str) and re.fullmatch("[0-9]{6}", code)):
        _fail("invalid")
    profile = registration.profile
    with profile.connections() as conn, conn.transaction():
        if session:
            from backend.local_tables.weekly_store import _scope
            user, binding, csrf = session
            scope, deadline = _scope(conn, profile, user, project_id, csrf)
            if scope != binding or expected_uid != user.user_id:
                _fail("restricted")
        uid, login, target = _check(conn, registration, project_id, expected_uid)
        reason = registration._consume(conn, target, challenge_id, code)
        if not reason:
            proof = registration._sign("notification-v1", str(uid), login, registration.provider.owner)
            changed = conn.execute("""UPDATE product_auth.mailbox_proofs SET channel='brevo',proof=%s
                                      WHERE user_id=%s AND channel='local'""", (proof, uid))
            if changed.rowcount != 1:
                _fail("restricted")
            # Only empty rehearsal preference shells may be replaced. Access
            # creates a clean version with all flags off under the new identity.
            conn.execute("DELETE FROM product_facade.weekly_mail WHERE owner_user_id=%s", (uid,))
        if session and not conn.execute("SELECT clock_timestamp()<%s", (deadline,)).fetchone()[0]:
            _fail("restricted")
    if reason:
        _fail(reason)
