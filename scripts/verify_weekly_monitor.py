"""MON-03/04/05 on one fresh loopback PG17 with synthetic sales and synthetic logins."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import time
from unittest.mock import patch
from uuid import UUID, uuid4

from backend.local_tables import weekly_feed, weekly_monitor
from scripts import studio_preview as preview
from scripts import verify_studio_sync as sync
from scripts.verify_weekly_journal import database


def verify_feed(profile):
    with profile.connections() as conn, conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL ROLE eac_weekly_read")
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            allowed, = conn.execute(
                "SELECT has_table_privilege(current_user, 'eac_weekly_demo.daily', %s)", (privilege,)
            ).fetchone()
            assert allowed is False
        for column in ("business_day", "product", "units", "sales_cents", "refund_cents", "cost_cents", "currency"):
            allowed, = conn.execute(
                "SELECT has_column_privilege(current_user, 'eac_weekly_demo.daily', %s::name, 'SELECT')", (column,)
            ).fetchone()
            assert allowed is True
    today = datetime.now(timezone.utc).date()
    distant_sunday = today + timedelta(days=56 + 6 - today.weekday())
    try:
        weekly_feed.fetch(profile, distant_sunday)
    except weekly_feed.FeedError as exc:
        assert str(exc) == "stale"
    else:
        raise AssertionError("Missing source week produced a report")
    print("PASS fixed read-only sales relation and missing-week refusal", flush=True)


def schedule(mode, clock, *, alerts=False, version=""):
    return dict(version=version, mode=mode, zone="UTC", time=clock, alerts=alerts, confirmed=True)


def off(state):
    assert state["status"] == "off" and not state["enabled"] and state["version"] == ""
    assert not state["reports"] and not state["messages"] and state["nextAt"] is None


def invoke(client, path, op, state, expected=200):
    return client.call(path + op, {"version": state["version"]}, expected=(expected,))


def concurrent_edit(owner, peer, path):
    # Keep both possible deadlines well away from the running host's real clock.
    now = datetime.now(timezone.utc)
    times = [(now + timedelta(hours=h)).strftime("%H:%M") for h in (1, 2, 3)]
    initial = owner.call(path + "save", schedule("manual", times[0]))
    assert peer.call(path + "load", {}) == initial
    start = Barrier(2, timeout=10)

    def edit(client, clock):
        data = schedule("manual", clock, version=initial["version"])
        start.wait()
        return client.call(path + "save", data, expected=(200, 409))

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, (owner, peer), times[1:]))
    winner, = [i for i, response in enumerate(results) if response.get("version")]
    assert "detail" in results[1 - winner]
    current = results[winner]
    assert current["time"] == times[winner + 1] and current["version"] != initial["version"]
    assert current["expires"] == initial["expires"]
    invoke(peer, path, "disconnect", initial, 409)
    assert current == owner.call(path + "load", {}) == peer.call(path + "load", {})
    print("PASS two writers, one committed edit, stale disconnect denied", flush=True)
    return current


def verify_report(report, sunday):
    # Independently frozen 7-day totals for the public synthetic SQL fixture.
    def totals(end):
        if end.isocalendar().week % 2 == 0:
            return dict(units=231, sales="4270.00", contribution="609.00")
        return dict(units=259, sales="4830.00", contribution="861.00")

    assert report["start"] == (sunday - timedelta(days=13)).isoformat()
    assert report["end"] == sunday.isoformat() and report["currency"] == "AUD"
    assert report["prior"] == totals(sunday - timedelta(days=7))
    assert report["current"] == totals(sunday)
    risk, = [f for f in report["findings"] if f["kind"] == "risk"]
    assert risk["product"] == "Cloud Tote" and risk["units"] == 140
    assert risk["contribution"] == "-210.00" and risk["impact"] == "210.00"
    grew = report["current"]["units"] > report["prior"]["units"]
    assert len(report["findings"]) == (2 if grew else 1)
    if grew:
        gain, = [f for f in report["findings"] if f["kind"] == "opportunity"]
        assert gain["product"] == "Day Pack" and gain["units"] == 84
        assert gain["contribution"] == "756.00" and gain["impact"] == "252.00"


def run_now(owner, path):
    saved = owner.call(path + "save", schedule("postgres", "09:00", alerts=False))
    first = invoke(owner, path, "run", saved)
    assert first["lastRead"] and len(first["reports"]) == 1
    today = datetime.now(timezone.utc).date()
    verify_report(first["reports"][0], today - timedelta(days=today.weekday() + 1))
    assert [m["kind"] for m in first["messages"]] == ["report"]
    again = invoke(owner, path, "run", first)
    assert again["messages"] == first["messages"] and len(again["reports"]) == 1
    manual = owner.call(path + "save", schedule("manual", "09:00", version=again["version"]))
    assert not manual["reports"] and not manual["messages"]
    off(invoke(owner, path, "disconnect", manual))
    off(owner.call(path + "load", {}))
    print("PASS on-demand comparison, muted alert, same-week dedup and source withdrawal", flush=True)


def exercise(profile):
    verify_feed(profile)
    examples = preview.sample_files()
    email = uuid4().hex + "@example.com"
    with sync.web(profile):
        owner = sync.Browser(email)
        pid = sync.project(owner, "Monday sales")
        base = "/product-api/v2/projects/" + pid
        path = base + "/tables/weekly-monitor/"
        owner.call(path + "load", {}, expected=(404,))
    with sync.web(profile, weekly_examples=examples):
        peer = owner.another(email)
        other_email = uuid4().hex + "@example.com"
        other = sync.Browser(other_email)
        manual_id = sync.project(owner, "Monday upload")
        manual = path.replace(pid, manual_id)
        off(owner.call(path + "load", {}))
        data = schedule("postgres", "09:00", alerts=True)
        for changes in (dict(confirmed=False), dict(time="24:01"), dict(zone="invalid"),
                        dict(mode="other"), dict(source="custom"), dict(alerts=1)):
            owner.call(path + "save", dict(data, **changes), expected=(422,))
        for client, headers, code in ((owner, {"Cookie": ""}, 401), (owner, {"X-CSRF-Token": ""}, 403),
                                      (owner, {"Origin": "https://other.example"}, 403), (other, {}, 404)):
            denied = client.call(path + "save", data, expected=(code,), headers=headers)
            assert "reports" not in denied and "version" not in denied
        off(owner.call(path + "load", {}))
        run_now(owner, path)
        reminder = concurrent_edit(owner, peer, manual)
        before = int(time.time())
        active = owner.call(path + "save", dict(data, time=reminder["time"]))
        due = active["nextAt"]
        monday = datetime.fromtimestamp(due, timezone.utc)
        assert 0 < due - before <= 7 * 86400 and monday.weekday() == 0
        assert monday.strftime("%H:%M") == active["time"] and due == reminder["nextAt"]
        assert before <= active["expires"] - 28 * 86400 <= int(time.time())
        paused = invoke(peer, path, "pause", active)
        assert paused["status"] == "paused" and not paused["enabled"]
        invoke(owner, path, "run", paused, 409)
        assert owner.call(path + "load", {}) == paused
        assert owner.call(manual + "load", {}) == reminder
        for client in (owner, other, peer):
            preview.logout(client)
        owner.call(path + "load", {}, expected=(401,))
    # Deliberately advance only the scheduler clock. No active HTTP sessions,
    # client polling, system clock changes or notification network calls.
    assert weekly_monitor.tick(profile, now=due - 1) == 0
    assert weekly_monitor.tick(profile, now=due) == 1
    assert weekly_monitor.tick(profile, now=due) == 0
    with sync.web(profile, weekly_examples=examples):
        session = owner.another(email)
        sent = session.call(manual + "load", {})
        notice, = sent["messages"]
        assert notice["kind"] == "reminder" and not notice["read"] and not sent["reports"]
        assert sent["lastRead"] is None and sent["nextAt"] == due + 7 * 86400
        assert session.call(path + "load", {}) == paused
        resumed = invoke(session, path, "resume", paused)
        assert resumed["nextAt"] == due and resumed["expires"] == active["expires"]
        off(invoke(session, manual, "disconnect", sent))
        preview.logout(session)
    print("PASS default disabled, consent, project and session isolation, paused source, reminder only", flush=True)

    assert weekly_monitor.tick(profile, now=due) == 1
    assert weekly_monitor.tick(profile, now=due) == 0
    before_restart = database(profile)
    sync.state.docker("restart", profile.container)
    sync.state.wait_database(profile)
    assert database(profile) > before_restart
    sunday = monday.date() - timedelta(days=1)
    with sync.web(profile, weekly_examples=examples):
        session = owner.another(email)
        delivered = session.call(path + "load", {})
        assert delivered["nextAt"] == due + 7 * 86400 and delivered["lastRead"]
        report, = delivered["reports"]
        verify_report(report, sunday)
        messages = delivered["messages"]
        assert sorted(m["kind"] for m in messages) == ["report", "risk"]
        assert all(not m["read"] and m["end"] == sunday.isoformat() for m in messages)
        denied = other.another(other_email)
        assert "reports" not in denied.call(path + "load", {}, expected=(404,))
        preview.logout(denied)
        read = invoke(session, path, "read", delivered)
        assert read["messages"] == [dict(m, read=True) for m in messages]
        assert session.call(path + "load", {}) == read
        preview.logout(session)
    print("PASS PG17 restart, scheduled report arithmetic, loss alert and durable inbox", flush=True)

    next_due = delivered["nextAt"]
    start = Barrier(2, timeout=10)

    def wake(_):
        start.wait()
        return weekly_monitor.tick(profile, now=next_due)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(wake, range(2))) == [0, 1]
    assert weekly_monitor.tick(profile, now=next_due) == 0
    with sync.web(profile, weekly_examples=examples):
        session = owner.another(email)
        later = session.call(path + "load", {})
        latest, earlier = later["reports"]
        assert earlier == report and later["expires"] == active["expires"]
        verify_report(latest, sunday + timedelta(days=7))
        assert sorted(m["kind"] for m in later["messages"]) == ["report", "report", "risk"]
        assert len({m["id"] for m in later["messages"]}) == 3
        row = next(r for r in session.projects() if r["project_id"] == pid)
        archived = session.call(base + "/trash", dict(expected_version=row["project_version"]))
        session.call(path + "load", {}, expected=(404,))
        session.call(base + "/restore", dict(expected_version=archived["project_version"]))
        off(session.call(path + "load", {}))
        reconnected = session.call(path + "save", data)
        with profile.connections() as conn, conn.transaction():
            changed = conn.execute("""
                UPDATE product_auth.project_owners SET state='revoked', revoked_at=clock_timestamp(),
                    authorization_version=authorization_version+1
                WHERE project_id=%s AND state='active'""", (UUID(pid),))
            assert changed.rowcount == 1
        session.call(path + "load", {}, expected=(404,))
        invoke(session, path, "run", reconnected, 404)
        preview.logout(session)
    assert weekly_monitor.tick(profile, now=reconnected["nextAt"]) == 0
    with profile.connections() as conn:
        assert conn.execute("SELECT count(*) FROM product_facade.weekly_monitor").fetchone() == (0,)
    with sync.web(profile, weekly_examples=examples):
        session = owner.another(email)
        expires = session.call(manual + "save", data)["expires"]
        preview.logout(session)
    assert weekly_monitor.tick(profile, now=expires) == 0
    with profile.connections() as conn:
        assert conn.execute("SELECT count(*) FROM product_facade.weekly_monitor").fetchone() == (0,)
    print("PASS concurrent wake-ups, no repeat risk, archive/restore, revoked grants and expiry", flush=True)


def live_worker(profile):
    """Accelerate one deadline, then observe the real application scheduler while logged out."""
    email = uuid4().hex + "@example.com"
    with patch.object(weekly_monitor, "POLL", 1), sync.web(profile, weekly_examples=preview.sample_files()):
        owner = sync.Browser(email)
        project = sync.project(owner, "Background delivery")
        path = f"/product-api/v2/projects/{project}/tables/weekly-monitor/"
        clock = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%H:%M")
        # Only the first due time is compressed. The scheduler calculates its
        # next appointment with the ordinary Monday rule and real wall clock.
        with patch.object(weekly_monitor, "next_monday", lambda now, zone, clock: now + 6):
            saved = owner.call(path + "save", schedule("postgres", clock, alerts=True))
        assert not saved["reports"] and not saved["messages"]
        preview.logout(owner)
        assert time.time() < saved["nextAt"]

        # No API calls, job dispatch or user session between logout and the
        # committed report. Poll only this synthetic project's PG row.
        deadline = time.monotonic() + 25
        with profile.connections() as conn:
            while time.monotonic() < deadline:
                with conn.transaction():
                    conn.execute("SET TRANSACTION READ ONLY")
                    conn.execute("SET LOCAL statement_timeout = '2s'")
                    stored, = conn.execute(
                        "SELECT data FROM product_facade.weekly_monitor WHERE project_id=%s",
                        (UUID(project),),
                    ).fetchone()
                if stored["messages"]:
                    break
                time.sleep(.25)
            else:
                raise TimeoutError("Application scheduler did not publish while logged out")

        # Allow another polling cycle before checking persistence and dedup.
        time.sleep(1.5)
        session = owner.another(email)
        delivered = session.call(path + "load", {})
        assert delivered == stored and delivered["version"] != saved["version"]
        report, = delivered["reports"]
        assert saved["nextAt"] <= report["at"] == delivered["lastRead"] <= time.time()
        day = datetime.fromtimestamp(report["at"], timezone.utc).date()
        verify_report(report, day - timedelta(days=day.weekday() + 1))
        assert sorted(m["kind"] for m in delivered["messages"]) == ["report", "risk"]
        assert all(not m["read"] and m["end"] == report["end"] for m in delivered["messages"])
        next_run = datetime.fromtimestamp(delivered["nextAt"], timezone.utc)
        assert delivered["nextAt"] > time.time() and next_run.weekday() == 0 and next_run.strftime("%H:%M") == clock
        off(invoke(session, path, "disconnect", delivered))
        preview.logout(session)
    print("PASS background scheduler while logged out, one report and one risk, next Monday restored", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    try:
        preview.probe.check()
        port = sync.state.free(0)
        assert port > 20000
        origin = f"http://127.0.0.1:{port}"
        with patch.multiple(sync, PORT=port, ORIGIN=origin), patch.multiple(sync.Browser, port=port, origin=origin):
            with sync.disposable() as profile:
                database(profile)
                exercise(profile)
                live_worker(profile)
    except preview.probe.Blocked as exc:
        print("BLOCKED", exc)
        return 1
    except Exception as exc:
        frame = exc.__traceback__
        lines = []
        while frame:
            if frame.tb_frame.f_code.co_filename == __file__:
                lines.append(str(frame.tb_lineno))
            frame = frame.tb_next
        # Never log response bodies, credentials, account, database or query text.
        print("FAILED", type(exc).__name__, "verify_weekly_monitor.py", " -> ".join(lines))
        if type(exc) is AssertionError and len(exc.args) == 1 and type(exc.args[0]) is tuple:
            pair = exc.args[0]
            if (len(pair) == 2 and type(pair[1]) is tuple
                    and all(type(n) is int and 100 <= n <= 599 for n in (pair[0], *pair[1]))):
                print("HTTP", pair[0], "expected", pair[1])
        return 1
    print("PASS disposable profile and PostgreSQL cleanup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
