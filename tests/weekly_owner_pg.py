"""Disposable PG17: verify a notification mailbox without changing the login.

Run explicitly with python -B -m tests.weekly_owner_pg. The external provider
is replaced before issuing any challenge and stays replaced through shutdown.
"""

from datetime import datetime, timezone
import re
from unittest.mock import patch
from uuid import UUID, uuid4

from backend.auth.models import AuthServiceError
from backend.auth.signup import Registration
from backend.local_tables import brevo_delivery as api, weekly_mail as mail, weekly_monitor as monitor, weekly_smtp
from scripts import studio_preview as preview, verify_registration as signup, verify_studio_sync as sync
from scripts.verify_weekly_journal import database
from scripts.verify_weekly_mail import future_clock, paths, save, stored
from scripts.verify_weekly_monitor import schedule


def denied(action, *args):
    try:
        action(*args)
    except AuthServiceError:
        return
    raise AssertionError("Expected verification refusal")


def exercise(profile, send):
    from backend.auth.owner_mail import issue_sample, confirm_sample

    login, address = (uuid4().hex + "@example.com" for _ in range(2))
    provider = api.BrevoConfig(sender="sender@example.com", owner=address, api_key="x"*40)
    live = Registration(profile, provider)
    local = Registration(profile)
    with sync.web(profile, weekly_examples=preview.sample_files(), registration=local):
        client = signup.client()
        ticket = signup.issue(client, login)
        uid = signup.signup(client, signup.form(client, login, ticket, ticket["preview_code"]))
        pid = sync.project(client, "Weekly review")
        other_id = sync.project(client, "Independent project")
        inbox, plans = paths(pid)
        other, _ = paths(other_id)
        before = client.call(inbox + "load", {})
        assert before["verified"] and before["channel"] == "local" and before["address"] == login
        client.call(other + "load", {})
        project = UUID(pid)
        with profile.connections() as conn:
            assert live.recipient(conn, uid) is None
        active = save(client, inbox, before)
        denied(issue_sample, live, project)
        send.assert_not_called()
        assert client.call(inbox + "load", {}) == active
        old = client.call(inbox + "disconnect", {"version": active["version"]})
        preview.logout(client)
    print("PASS local proof cannot deliver externally, active rehearsal preferences cannot be promoted")

    with patch.object(weekly_smtp, "send", side_effect=AssertionError("No local fallback")) as fallback:
        challenge = issue_sample(live, project)
        assert isinstance(challenge, str) and challenge and send.call_count == 1
        config, recipient, _, subject, plain, html = send.call_args.args
        pin, = re.findall(r"(?m)^([0-9]{6})\r?$", plain)
        assert config == provider and recipient == address and "样信" in subject and pin not in subject
        for part in (plain, html):
            assert pin in part and "Cloud Tote" in part and "-210.00" in part
            assert login not in part and "127.0.0.1" not in part
        denied(issue_sample, live, project)
        wrong = f"{(int(pin)+1) % 1000000:06d}"
        denied(confirm_sample, live, project, challenge, wrong)
        with profile.connections() as conn:
            assert live.recipient(conn, uid) is None and local.recipient(conn, uid)[0] == login
        # Exercise the authenticated recovery panel without contacting a real transport.
        with patch.object(live, "owner_delivery", True), sync.web(
                profile, weekly_examples=preview.sample_files(), registration=live):
            session = client.another(login)
            session.csrf = session.call("/auth-api/session")["csrf_token"]
            assert session.call(inbox + "load", {})["ownerChallenge"] == challenge
            assert "ownerChallenge" not in session.call(other + "load", {})
            proof = dict(challenge=challenge, code=pin)
            session.call(other + "confirm-owner", proof, expected=(422,))
            session.call(inbox + "confirm-owner", dict(proof, to=address), expected=(422,))
            session.call(inbox + "confirm-owner", dict(proof, code=wrong), expected=(422,))
            result = session.call(inbox + "confirm-owner", proof)
            assert result["notificationOnly"] and result["address"] == address
            assert "ownerChallenge" not in result and result["channel"] == "brevo"
            session.call(inbox + "confirm-owner", proof, expected=(422,))
            preview.logout(session)
        denied(confirm_sample, live, project, challenge, pin)
        assert send.call_count == 1
        print("PASS one synthetic sample, cooldown, incorrect code refusal and single-use confirmation")

        with sync.web(profile, weekly_examples=preview.sample_files(), registration=live):
            peer = client.another(login)
            session = peer.call("/auth-api/session")
            peer.csrf = session["csrf_token"]
            assert session["user"]["user_id"] == uid and session["user"]["account"] == login
            current, untouched = (peer.call(path + "load", {}) for path in (inbox, other))
            for row in (current, untouched):
                assert row["verified"] and row["channel"] == "brevo" and row["address"] == address
                assert not row["messages"] and not any(row[k] for k in mail.PREFS)
            save(peer, inbox, old, expected=409)
            prefs = dict(version=current["version"], lang="zh", reminders=True, reports=False,
                         alerts=False, details=False)
            clock = future_clock()
            request = dict(schedule("manual", clock), weekday=3, mail=prefs)
            peer.call(plans + "save", dict(request, mail=dict(prefs, to=login)), expected=(422,))
            saved = peer.call(plans + "save", request)
            due = saved["nextAt"]
            slot = datetime.fromtimestamp(due, timezone.utc)
            assert slot.weekday() == 3 and slot.strftime("%H:%M") == clock
            assert peer.call(other + "load", {}) == untouched
            assert address not in str(stored(profile, pid))
            preview.logout(peer)
        print("PASS same login and projects, no subscription inherited, stale version and address override refused")

        for now, expected in ((due-1, 0), (due, 1), (due, 0)):
            assert monitor.tick(profile, now=now, registration=live) == expected
            assert send.call_count == (1 if now < due else 2)
        config, recipient, _, subject, plain, html = send.call_args.args
        assert config == provider and recipient == address and "更新" in subject
        assert all("Cloud Tote" not in part and "验证码" not in part for part in (plain, html))
        row = stored(profile, pid)
        assert row["delivery"] == "accepted" and not row["queue"] and not row["messages"]
        with profile.connections() as conn, conn.transaction():
            assert conn.execute("DELETE FROM product_auth.mailbox_proofs WHERE user_id=%s", (uid,)).rowcount == 1
        assert monitor.tick(profile, now=due+7*86400, registration=live) == 1
        assert send.call_count == 2
        fallback.assert_not_called()
    print("PASS Thursday after logout, one simulated provider call at the selected time, revocation stops delivery")


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    preview.probe.check()
    port = sync.state.free(0)
    assert port > 20000
    origin = f"http://127.0.0.1:{port}"
    with patch.multiple(sync, PORT=port, ORIGIN=origin), patch.multiple(sync.Browser, port=port, origin=origin), \
            patch.object(api, "send", return_value=None) as send:
        with sync.disposable() as profile:
            database(profile)
            exercise(profile, send)
    print("PASS disposable PG17 cleanup")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        frame = exc.__traceback__
        while frame:
            print("FAILED", type(exc).__name__, frame.tb_frame.f_code.co_name, frame.tb_lineno)
            frame = frame.tb_next
        raise SystemExit(1) from None
