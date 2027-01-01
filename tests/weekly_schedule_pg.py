"""Run explicitly with python -B -m tests.weekly_schedule_pg. Disposable PG17, local mail only."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from backend.auth.signup import Registration
from backend.local_tables import weekly_monitor as monitor
from backend.local_tables.weekly_routes import sign
from scripts import studio_preview as preview, verify_registration as signup, verify_studio_sync as sync
from scripts.verify_weekly_journal import database
from scripts.verify_weekly_mail import future_clock, paths
from scripts.verify_weekly_monitor import schedule, verify_report


def legacy(profile, client, pid, path):
    """Restore the exact signed old shape in the disposable fixture only."""
    before = client.call(path + "save", schedule("manual", future_clock()))
    with profile.connections() as conn, conn.transaction():
        scope, data = conn.execute("SELECT binding,data FROM product_facade.weekly_monitor WHERE project_id=%s",
                                   (UUID(pid),)).fetchone()
        assert data.pop("weekday") == 0
        signature = sign(profile, "monitor-v1", scope, data)
        conn.execute("UPDATE product_facade.weekly_monitor SET data=%s,signature=%s WHERE project_id=%s",
                     (Jsonb(data), signature, UUID(pid)))
    assert client.call(path + "load", {}) == before
    with profile.connections() as conn:
        row = conn.execute("SELECT data,signature FROM product_facade.weekly_monitor WHERE project_id=%s",
                           (UUID(pid),)).fetchone()
        assert row == (data, signature)
    return before


def exercise(profile):
    registration = Registration(profile)
    assert registration.provider is None
    email = uuid4().hex + "@example.com"
    with sync.web(profile, weekly_examples=preview.sample_files(), registration=registration):
        c = signup.client()
        ticket = signup.issue(c, email)
        uid = signup.signup(c, signup.form(c, email, ticket, ticket["preview_code"]))
        jobs = []
        for day, auto in ((2, False), (5, True)):
            pid = sync.project(c, "Scheduled report" if auto else "Upload reminder")
            inbox, path = paths(pid)
            initial = c.call(inbox + "load", {})
            assert initial["verified"] and initial["channel"] == "local" and not initial["messages"]
            previous = legacy(profile, c, pid, path) if not auto else c.call(path + "load", {})
            mail = dict(version=initial["version"], lang="zh", reminders=True, reports=auto,
                        alerts=auto, details=auto)
            clock = future_clock()
            data = schedule("postgres" if auto else "manual", clock, alerts=auto, version=previous["version"])
            data.update(weekday=day, mail=mail)
            c.call(path + "save", dict(data, weekday=True), expected=(422,))
            c.call(path + "save", dict(data, mail=dict(mail, to=email)), expected=(422,))
            c.call(path + "save", dict(data, mail=dict(mail, version="0"*32)), expected=(409,))
            assert c.call(path + "load", {}) == previous
            saved = c.call(path + "save", data)
            assert saved["weekday"] == day and "mail" not in saved and email not in str(saved)
            if not auto:
                assert saved["expires"] == previous["expires"]
            due = datetime.fromtimestamp(saved["nextAt"], timezone.utc)
            assert due.weekday() == day and due.strftime("%H:%M") == clock
            current = c.call(inbox + "load", {})
            assert current["version"] != mail["version"] and current["expires"] and not current["messages"]
            assert all(current[k] == v for k, v in mail.items() if k != "version")
            # Either stale version must roll back both edits, including a source change.
            updated = dict(mail, version=current["version"], reminders=False)
            c.call(path + "save", dict(data, mail=updated), expected=(409,))
            c.call(path + "save", dict(data, version=saved["version"], weekday=6), expected=(409,))
            assert c.call(path + "load", {}) == saved and c.call(inbox + "load", {}) == current
            jobs.append((saved["nextAt"], inbox, path, current, auto))
        preview.logout(c)
    print("PASS legacy signed Monday read, registered address, weekday persistence and dual-version rollback")
    for due, *_ in sorted(jobs):
        assert monitor.tick(profile, now=due-1, registration=registration) == 0
        assert monitor.tick(profile, now=due, registration=registration) == 1
        assert monitor.tick(profile, now=due, registration=registration) == 0
    with sync.web(profile, weekly_examples=preview.sample_files(), registration=registration):
        peer = c.another(email)
        for due, inbox, path, initial, auto in jobs:
            state = peer.call(path + "load", {})
            sent = peer.call(inbox + "load", {})
            letter, = sent["messages"]
            assert sent["delivery"] == "sent" and sent["expires"] == initial["expires"]
            assert letter["kind"] == ("report" if auto else "reminder") and letter["at"] == due
            assert state["nextAt"] == due + 7*86400 and state["weekday"] == (5 if auto else 2)
            day = datetime.fromtimestamp(due, timezone.utc).date()
            sunday = day - timedelta(days=day.weekday()+1)
            assert all(m["end"] == sunday.isoformat() for m in state["messages"])
            if auto:
                report, = state["reports"]
                verify_report(report, sunday)
                assert "Cloud Tote" in letter["plain"] and "风险" in letter["subject"]
            else:
                assert not state["reports"] and "Cloud Tote" not in letter["plain"]
            assert "每周分析 → 分析设置 → 每周提醒" in letter["plain"]
        print("PASS Wednesday reminder and Saturday report with risk, one local letter each after logout")
        # The synthetic automatic plan is the second fixture above.
        assert auto and state["reports"]
        # A stale switch would delete previous reports and mail if rollback were incomplete.
        switch = dict(schedule("manual", "08:30", version=state["version"]), weekday=4)
        prefs = dict(version=sent["version"], lang="en", reminders=True, reports=False, alerts=False, details=False)
        peer.call(path + "save", dict(switch, mail=dict(prefs, version="0"*32)), expected=(409,))
        assert peer.call(path + "load", {}) == state and peer.call(inbox + "load", {}) == sent
        with profile.connections() as conn, conn.transaction():
            conn.execute("DELETE FROM product_auth.mailbox_proofs WHERE user_id=%s", (uid,))
        peer.call(path + "save", dict(switch, mail=prefs), expected=(409,))
        assert peer.call(path + "load", {}) == state
        preview.logout(peer)
    print("PASS revoked identity blocks joint save and preserves the existing series")


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    preview.probe.check()
    port = sync.state.free(0)
    assert port > 20000
    origin = f"http://127.0.0.1:{port}"
    with patch.multiple(sync, PORT=port, ORIGIN=origin), patch.multiple(sync.Browser, port=port, origin=origin):
        with sync.disposable() as profile:
            database(profile)
            exercise(profile)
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
