"""Signup → two projects → opt-in → reports. Disposable PG17, never contact Brevo."""
from concurrent.futures import ThreadPoolExecutor
import re
import secrets
import sys
import time
from unittest.mock import patch
from uuid import uuid4

from backend.auth.signup import Registration
from backend.local_tables import brevo_delivery as api, weekly_mail as mail, weekly_smtp, weekly_monitor as monitor
from scripts import studio_preview as preview, verify_studio_sync as sync
from scripts.verify_weekly_journal import database
from scripts.verify_weekly_mail import paths, save, stored, future_clock
from scripts.verify_weekly_monitor import invoke, schedule

CODE = "/auth-api/registration-code"
REGISTER = "/auth-api/register"


def client():
    # The legacy sync client expects an auth cookie on its very first request.
    c = sync.Browser.__new__(sync.Browser)
    c.cookie = "unused=1"
    c.login_key = secrets.token_urlsafe(24) + "Ab9"
    return c


def issue(c, account, expected=200):
    return c.call(CODE, dict(account=account, lang="zh"), expected=(expected,))


def form(c, email, ticket, pin):
    return dict(account=email, password=c.login_key, display_name="Demo",
                verification_id=ticket["verification_id"], verification_code=pin)


def signup(c, body):
    c.cookie = ""
    view = c.call(REGISTER, body, expected=(201,))
    assert c.cookie and view["user"]["account"] == body["account"].strip().lower()
    assert "verification" not in str(view)
    c.csrf = view["csrf_token"]
    return view["user"]["user_id"]


def age(profile, secs):
    with profile.connections() as conn, conn.transaction():
        conn.execute("UPDATE product_auth.signup_challenges SET issued=issued-%s", (secs,))


def local(profile):
    registration = Registration(profile)
    email = uuid4().hex + "@example.com"
    with sync.web(profile, weekly_examples=preview.sample_files(), registration=registration):
        c = client()
        assert c.call("/auth-api/config")["email_verification"] == "local"
        c.call(REGISTER, c.registration(email), expected=(422,))
        c.call(CODE, dict(account=email, lang="zh"), headers={"Origin": "https://example.invalid"}, expected=(403,))
        c.call(CODE, dict(account=email, lang="zh", to=email), expected=(422,))
        first = issue(c, email.upper())
        assert set(first) == {"verification_id", "preview_code"}
        issue(c, email, 429)
        old = form(c, email, first, first["preview_code"])
        c.call(REGISTER, dict(old, account="different@example.com"), expected=(422,))
        age(profile, 61)
        second = issue(c, email)
        c.call(REGISTER, old, expected=(422,))
        good = form(c, email, second, second["preview_code"])
        age(profile, 601)
        c.call(REGISTER, good, expected=(422,))
        ticket = issue(c, email)
        wrong = "000000" if ticket["preview_code"] != "000000" else "111111"
        bad = form(c, email, ticket, wrong)
        for n in range(5):
            c.call(REGISTER, bad, expected=(422 if n < 4 else 429,))
        c.call(REGISTER, dict(bad, verification_code=ticket["preview_code"]), expected=(429,))
        age(profile, 61)
        issue(c, email, 429)
        with profile.connections() as conn:
            assert conn.execute("SELECT count(*) FROM product_auth.users WHERE account_normalized=%s",
                                (email,)).fetchone()[0] == 0
        print("PASS origin, unverified signup denied, account binding, rotation, expiry and lockout", flush=True)

        email = uuid4().hex + "@example.com"
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(lambda _: client().call(CODE, dict(account=email, lang="en"),
                                                              expected=(200, 429)), range(2)))
        ticket, = [r for r in replies if "preview_code" in r]
        good = form(c, email.upper(), ticket, ticket["preview_code"])
        uid = signup(c, good)
        assert client().call(REGISTER, good, expected=(422,))["detail"]["code"] == "auth_verification_invalid"
        other_mode = Registration(profile, api.BrevoConfig(sender="sender@example.com", owner=email, api_key="x"*40))
        with profile.connections() as conn, conn.transaction():
            assert other_mode.recipient(conn, uid) is None
        pid, pid2 = sync.project(c, "A"), sync.project(c, "B")
        path, _ = paths(pid)
        second, _ = paths(pid2)
        a, b = (c.call(p + "load", {}) for p in (path, second))
        for s in (a, b):
            assert s["channel"] == "local" and s["verified"] and s["address"] == email
            assert not s["expires"] and not s["messages"] and not any(s[k] for k in mail.PREFS)
        c.call(path + "issue", dict(version=a["version"], lang="en"), expected=(409,))
        c.call(path + "verify", dict(version=a["version"], code="000000"), expected=(409,))
        c.call(path + "sample", dict(version=a["version"], lang="en", to=email), expected=(422,))
        c.call(path + "save", {}, headers={"X-CSRF-Token": "other"}, expected=(403,))
        enabled = save(c, path, a)
        sample = c.call(path + "sample", dict(version=enabled["version"], lang="en"))
        assert sample["delivery"] == "sent" and "Cloud Tote" in sample["messages"][0]["plain"]
        assert c.call(second + "load", {}) == b and email not in str(stored(profile, pid))
        other = client()
        other_email = uuid4().hex + "@example.com"
        other_ticket = issue(other, other_email)
        signup(other, form(other, other_email, other_ticket, other_ticket["preview_code"]))
        other.call(path + "load", {}, expected=(404,))
        print("PASS one registration proof across projects, independent opt-in, no rebinding or recipient override", flush=True)
    with sync.web(profile, weekly_examples=preview.sample_files(), registration=Registration(profile)):
        peer = c.another(email)
        assert peer.call(path + "load", {}) == sample
        reset = peer.call(path + "disconnect", dict(version=sample["version"]))
        assert reset["verified"] and reset["address"] == email and not reset["messages"] and not reset["reports"]
        save(c, path, a, expected=409)
        with profile.connections() as conn, conn.transaction():
            conn.execute("DELETE FROM product_auth.mailbox_proofs WHERE user_id=%s", (uid,))
        peer.call(path + "load", {}, expected=(409,))
        print("PASS sign-in after restart, unsubscribe, stale resubscription denied and verification revocation", flush=True)


def external_contract(profile):
    email = uuid4().hex + "@example.com"
    registration = Registration(profile, api.BrevoConfig(sender="sender@example.com", owner=email, api_key="x"*40))
    # The network boundary is mocked before starting the worker, down to the final tick.
    with patch.object(monitor, "POLL", 1), patch.object(api, "send", return_value=None) as send, \
            patch.object(weekly_smtp, "send", side_effect=AssertionError("No fallback")) as local_send, \
            sync.web(profile, weekly_examples=preview.sample_files(), registration=registration):
        c = client()
        assert c.call("/auth-api/config")["email_verification"] == "brevo"
        issue(c, "other@example.com", 403)
        send.assert_not_called()
        ticket = issue(c, email)
        assert set(ticket) == {"verification_id"}
        _, recipient, mid, subject, plain, html = send.call_args.args
        code, = re.findall(r"(?m)^([0-9]{6})$", plain)
        assert code in html and code not in subject and recipient == email and mid == ticket["verification_id"]
        uid = signup(c, form(c, email, ticket, code))
        pid = sync.project(c, "Notification")
        path, plans = paths(pid)
        a = c.call(path + "load", {})
        assert a["address"] == email and a["channel"] == "brevo" and a["verified"] and not a["messages"]
        assert send.call_count == 1
        enabled = save(c, path, a, details=False)
        sample = c.call(path + "sample", dict(version=enabled["version"], lang="en"))
        assert sample["delivery"] == "accepted" and not sample["messages"] and send.call_count == 2
        assert "Cloud Tote" not in str(send.call_args.args[3:])
        save(c, path, sample, details=True)
        with patch.object(monitor, "next_monday", lambda now, zone, clock: now+6):
            plan = c.call(plans + "save", schedule("postgres", future_clock(), alerts=True))
        preview.logout(c)
        assert time.time() < plan["nextAt"]
        deadline = time.monotonic()+25
        while time.monotonic() < deadline:
            if send.call_count == 3:
                break
            time.sleep(.25)
        assert send.call_count == 3
        c = c.another(email)
        assert c.call(path + "load", {})["delivery"] == "accepted"
        result = c.call(plans + "load", {})
        invoke(c, plans, "run", result)
        assert send.call_count == 3
        assert "风险" in send.call_args.args[3] and "Cloud Tote" in send.call_args.args[4]
        assert all(x.args[1] == email and "127.0.0.1" not in str(x.args[3:]) for x in send.call_args_list)
        assert not c.call(path + "load", {})["messages"]
        print("PASS background worker reached simulated provider after logout, no same-week resend", flush=True)
        pid2 = sync.project(c, "Private")
        path2, _ = paths(pid2)
        second = c.call(path2 + "load", {})
        send.side_effect = weekly_smtp.DeliveryError("retry")
        queued = c.call(path2 + "sample", dict(version=second["version"], lang="zh"))
        assert queued["delivery"] == "queued" and send.call_count == 4
        with profile.connections() as conn, conn.transaction():
            conn.execute("UPDATE product_auth.users SET account_normalized=%s WHERE user_id=%s",
                         (uuid4().hex + "@example.com", uid))
        job, = stored(profile, pid2)["queue"]
        mail.tick(profile, now=job["due"], registration=registration)
        assert stored(profile, pid2) is None and send.call_count == 4
        local_send.assert_not_called()
        print("PASS simulated provider only, no code leak, default privacy, report plus alert, dedup, stale address retry blocked", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    preview.probe.check()
    port = sync.state.free(0)
    assert port > 20000
    with patch.multiple(sync, PORT=port, ORIGIN=f"http://127.0.0.1:{port}"), \
            patch.multiple(sync.Browser, port=port, origin=f"http://127.0.0.1:{port}"):
        with sync.disposable() as profile:
            database(profile)
            local(profile)
            external_contract(profile)
    print("PASS registration integration and disposable cleanup")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        frame = exc.__traceback__
        while frame:
            print("FAILED", type(exc).__name__, frame.tb_frame.f_code.co_name, frame.tb_lineno, file=sys.stderr)
            frame = frame.tb_next
        raise SystemExit(1) from None
