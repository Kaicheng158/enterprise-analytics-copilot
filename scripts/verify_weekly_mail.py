"""MON-06 through MON-09: disposable PG17, synthetic accounts and loopback SMTP."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import re
import time
from unittest.mock import patch
from uuid import UUID, uuid4

from backend.local_tables import weekly_mail as mail, weekly_monitor as monitor, weekly_smtp as smtp
from scripts import studio_preview as preview, verify_studio_sync as sync
from scripts.verify_weekly_journal import database
from scripts.verify_weekly_monitor import invoke, schedule, verify_report


def paths(pid):
    root = f"/product-api/v2/projects/{pid}/tables/"
    return root + "weekly-mail/", root + "weekly-monitor/"


def stored(profile, pid):
    with profile.connections() as conn, conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY")
        row = conn.execute("SELECT data FROM product_facade.weekly_mail WHERE project_id=%s",
                           (UUID(pid),)).fetchone()
    return row[0] if row else None


def issue(client, path):
    state = client.call(path + "issue", dict(version="", lang="zh"))
    assert state["delivery"] == "sent" and state["pending"] and not state["verified"]
    assert not {"nonce", "queue", "failures"}.intersection(state)
    letter, = state["messages"]
    assert letter["kind"] == "verify"
    code, = re.findall(r"(?m)^([0-9]{6})\r?$", letter["plain"])
    assert code in letter["html"] and code not in letter["subject"]
    return state, code


def confirm(client, path):
    state, code = issue(client, path)
    result = client.call(path + "verify", dict(version=state["version"], code=code))
    assert result["verified"] and not result["messages"] and not result["pending"]
    assert not any(result[k] for k in mail.PREFS)
    return result


def save(client, path, state, expected=200, **overrides):
    data = dict(version=state["version"], lang="zh", reports=True, alerts=True, reminders=True, details=True)
    return client.call(path + "save", dict(data, **overrides), expected=(expected,))


def future_clock():
    return (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%H:%M")


def verify_consent(profile):
    email = uuid4().hex + "@example.com"
    with sync.web(profile):
        owner = sync.Browser(email)
        pid = sync.project(owner, "Weekly sales")
        path, _ = paths(pid)
        owner.call(path + "load", {}, expected=(404,))
    with sync.web(profile, weekly_examples=preview.sample_files()):
        other = sync.Browser(uuid4().hex + "@example.com")
        peer = owner.another(email)
        untouched = owner.call(path + "load", {})
        assert not untouched["verified"] and not untouched["messages"] and not untouched["version"]
        assert re.fullmatch(r"studio-[0-9a-f]{16}@example\.invalid", untouched["address"])
        assert stored(profile, pid) is None
        for client, headers, code in ((other, {}, 404), (owner, {"Cookie": ""}, 401),
                                      (owner, {"X-CSRF-Token": ""}, 403),
                                      (owner, {"Origin": "https://other.example"}, 403)):
            denied = client.call(path + "issue", dict(version="", lang="zh"), expected=(code,), headers=headers)
            assert "address" not in denied and "messages" not in denied
        owner.call(path + "issue", dict(version="", lang="zh", address=untouched["address"]), expected=(422,))
        assert stored(profile, pid) is None
        challenge, code = issue(owner, path)
        v = challenge["version"]
        owner.call(path + "issue", dict(version=v, lang="zh"), expected=(429,))
        owner.call(path + "sample", dict(version=v, lang="zh"), expected=(409,))
        save(owner, path, challenge, 409)
        assert "messages" not in other.call(path + "load", {}, expected=(404,))
        wrong = f"{(int(code)+1) % 1000000:06d}"
        owner.call(path + "verify", dict(version=v, code=wrong), expected=(422,))
        assert not owner.call(path + "load", {})["verified"]
        verified = peer.call(path + "verify", dict(version=v, code=code))
        assert verified["verified"] and not verified["messages"] and not verified["pending"]
        assert not any(verified[k] for k in mail.PREFS)
        peer.call(path + "verify", dict(version=v, code=code), expected=(409,))
        owner.call(path + "save", dict(version=verified["version"], lang="zh", reports=True, alerts=True,
                                       reminders=True, details=True, to=untouched["address"]), expected=(422,))
        active = save(owner, path, verified)
        save(peer, path, verified, 409, reports=False)
        invoke(peer, path, "disconnect", verified, 409)
        assert peer.call(path + "load", {}) == active
        sample = owner.call(path + "sample", dict(version=active["version"], lang="zh"))
        letter, = sample["messages"]
        assert sample["delivery"] == "sent" and letter["kind"] == "sample" and "样信" in letter["subject"]
        for body in (letter["html"], letter["plain"]):
            assert all(s in body for s in ("Cloud Tote", "-210.00", "861.00", "4,830.00", "+41.4%"))
        assert "Cloud Tote" not in letter["subject"]
        owner.call(path + "sample", dict(version=sample["version"], lang="zh"), expected=(429,))
        assert not invoke(peer, path, "disconnect", sample)["messages"]
        assert stored(profile, pid) is None
        print("PASS owner, CSRF, fixed mailbox, consent, failed code, stale edits, MIME sample and disconnect", flush=True)

        # Advance only the queue's deadline. The account/session clock is untouched.
        challenge, code = issue(owner, path)
        mail.tick(profile, now=challenge["codeExpires"])
        expired = owner.call(path + "load", {})
        assert not expired["pending"] and not expired["messages"] and not expired["verified"]
        owner.call(path + "verify", dict(version=expired["version"], code=code), expected=(410,))
        invoke(owner, path, "disconnect", expired)
        challenge, code = issue(owner, path)
        wrong = f"{(int(code)+1) % 1000000:06d}"
        for n in range(mail.ATTEMPTS):
            owner.call(path + "verify", dict(version=challenge["version"], code=wrong),
                       expected=(429 if n == mail.ATTEMPTS - 1 else 422,))
        blocked = owner.call(path + "load", {})
        assert blocked["blockedUntil"] and not blocked["messages"] and not blocked["verified"]
        owner.call(path + "verify", dict(version=blocked["version"], code=code), expected=(429,))
        for client in (owner, peer, other):
            preview.logout(client)
        print("PASS expired code cleanup, attempt limit and lockout", flush=True)


def background(profile):
    email = uuid4().hex + "@example.com"
    with patch.object(monitor, "POLL", 1), sync.web(profile, weekly_examples=preview.sample_files()):
        owner = sync.Browser(email)
        pid = sync.project(owner, "Mail schedule")
        path, plans = paths(pid)
        save(owner, path, confirm(owner, path))
        # Only the initial deadline is accelerated. No scheduler or mail calls after logout.
        with patch.object(monitor, "next_monday", lambda now, zone, clock: now+6):
            active = owner.call(plans + "save", schedule("postgres", future_clock(), alerts=True))
        preview.logout(owner)
        assert time.time() < active["nextAt"]
        deadline = time.monotonic()+25
        while time.monotonic() < deadline:
            doc = stored(profile, pid)
            if doc["messages"]:
                break
            time.sleep(.3)
        else:
            raise TimeoutError("No local message")
        letter, = doc["messages"]
        assert letter["kind"] == "report" and "风险" in letter["subject"] and not doc["queue"]
        assert letter["at"] >= active["nextAt"] and doc["delivery"] == "sent"
        assert all("Cloud Tote" in letter[k] and "-210.00" in letter[k] for k in ("html", "plain"))
        session = owner.another(email)
        completed = session.call(plans + "load", {})
        assert sorted(x["kind"] for x in completed["messages"]) == ["report", "risk"]
        latest, = completed["reports"]
        sunday = monitor.closed_sunday(latest["at"], "UTC")
        verify_report(latest, sunday)
        assert latest["current"]["contribution"] in letter["plain"]
        again = invoke(session, plans, "run", completed)
        assert again["messages"] == completed["messages"] and session.call(path + "load", {})["messages"] == [letter]
        invoke(session, plans, "disconnect", again)
        assert not session.call(path + "load", {})["messages"]
        preview.logout(session)
        print("PASS real background delivery after logout, combined report and risk once, repeat run dedup", flush=True)


def run_paused(profile):
    with sync.web(profile, weekly_examples=preview.sample_files()):
        owner = sync.Browser(uuid4().hex + "@example.com")
        pid = sync.project(owner, "Notification choices")
        path, plans = paths(pid)
        verified = confirm(owner, path)
        muted = save(owner, path, verified, reports=False, alerts=False, details=False, reminders=False)
        plan = owner.call(plans + "save", schedule("postgres", future_clock(), alerts=True))
        generated = invoke(owner, plans, "run", plan)
        assert generated["reports"] and not owner.call(path + "load", {})["messages"]
        invoke(owner, plans, "disconnect", generated)
        limited = save(owner, path, muted, alerts=False, details=False)
        plan = owner.call(plans + "save", schedule("postgres", future_clock(), alerts=True))
        generated = invoke(owner, plans, "run", plan)
        notice, = owner.call(path + "load", {})["messages"]
        assert notice["kind"] == "report" and "风险" not in notice["subject"]
        assert all(token not in notice[k] for k in ("html", "plain") for token in ("Cloud Tote", "-210.00"))
        invoke(owner, plans, "disconnect", generated)
        assert not owner.call(path + "load", {})["messages"]
        plan = owner.call(plans + "save", schedule("manual", future_clock()))
        with patch.object(smtp, "send", side_effect=smtp.DeliveryError("retry")):
            attempted = invoke(owner, plans, "run", plan)
        pending, = stored(profile, pid)["queue"]
        assert pending["kind"] == "reminder" and pending["tries"] == 1
        paused = invoke(owner, plans, "pause", attempted)
        assert not stored(profile, pid)["queue"]
        invoke(owner, plans, "run", paused, 409)
        invoke(owner, plans, "disconnect", paused)
        plan = owner.call(plans + "save", schedule("manual", future_clock()))
        with patch.object(smtp, "send", side_effect=smtp.DeliveryError("retry")):
            running = invoke(owner, plans, "run", plan)
        assert stored(profile, pid)["queue"]
        save(owner, path, limited, reminders=False)
        assert not stored(profile, pid)["queue"]
        mail.tick(profile, now=pending["due"] + 30)
        assert not owner.call(path + "load", {})["messages"]
        invoke(owner, plans, "disconnect", running)
        preview.logout(owner)
        print("PASS muted project, private summary, pause and opt-out cancel pending messages", flush=True)


def durable_retry(profile):
    email = uuid4().hex + "@example.com"
    with sync.web(profile, weekly_examples=preview.sample_files()):
        owner = sync.Browser(email)
        pid = sync.project(owner, "Durable delivery")
        path, plans = paths(pid)
        save(owner, path, confirm(owner, path))
        plan = owner.call(plans + "save", schedule("manual", future_clock()))
        with patch.object(smtp, "send", side_effect=smtp.DeliveryError("retry")):
            invoke(owner, plans, "run", plan)
        failed = stored(profile, pid)
        job, = failed["queue"]
        assert job["tries"] == 1 and not job["sending"] and not failed["messages"]

        # Stop a second delivery at the committed claim boundary. Its SMTP
        # outcome cannot be known after a crash, even if nothing reached the sink.
        interrupted = sync.project(owner, "Claim interrupted")
        pending, _ = paths(interrupted)
        with patch.object(mail, "dispatch", return_value=None):
            result = owner.call(pending + "issue", dict(version="", lang="en"))
        assert result["delivery"] == "queued" and not result["messages"]
        preview.logout(owner)
    with profile.connections() as conn:
        identities = conn.execute("""
            SELECT project_id, owner_user_id FROM product_facade.weekly_mail WHERE project_id=%s
        """, (UUID(interrupted),)).fetchone()
    claim = mail._phase(profile, identities)
    claimed, = stored(profile, interrupted)["queue"]
    assert claimed["sending"] and claimed["id"] == claim and claimed["tries"] == 1
    assert claimed["due"] > job["due"]
    before = database(profile)
    sync.state.docker("restart", profile.container)
    sync.state.wait_database(profile)
    assert database(profile) > before
    assert stored(profile, pid) == failed
    mail.tick(profile, now=job["due"]-1)
    assert stored(profile, pid) == failed
    with ThreadPoolExecutor(max_workers=2) as workers, patch.object(smtp, "send", wraps=smtp.send) as sent:
        list(workers.map(lambda _: mail.tick(profile, now=job["due"]), range(2)))
        assert sent.call_count == 1
    result = stored(profile, pid)
    letter, = result["messages"]
    assert result["delivery"] == "sent" and not result["queue"]
    assert letter["id"] == job["id"] and letter["kind"] == "reminder"
    print("PASS PG17 restart, retry deadline and two workers deliver one reminder", flush=True)
    assert stored(profile, interrupted)["queue"] == [claimed]
    with patch.object(smtp, "send", wraps=smtp.send) as sent:
        mail.tick(profile, now=claimed["due"])
        mail.tick(profile, now=claimed["due"] + 1)
        assert mail._phase(profile, identities, claim, claimed["due"] + 2) is None
        assert not sent.called
    unknown = stored(profile, interrupted)
    assert unknown["delivery"] == "unknown" and not unknown["messages"] and not unknown["queue"]
    print("PASS abandoned claim becomes unknown after restart, no retry or late completion", flush=True)
    with sync.web(profile, weekly_examples=preview.sample_files()):
        owner = owner.another(email)
        assert owner.call(path + "load", {})["messages"] == [letter]
        target = sync.project(owner, "Revocation")
        revoke, _ = paths(target)
        with patch.object(smtp, "send", side_effect=smtp.DeliveryError("retry")):
            owner.call(revoke + "issue", dict(version="", lang="en"))
        waiting, = stored(profile, target)["queue"]
        with profile.connections() as conn, conn.transaction():
            row = conn.execute("""
                UPDATE product_auth.project_owners SET state='revoked', revoked_at=clock_timestamp(),
                       authorization_version=authorization_version+1
                WHERE project_id=%s AND state='active'
            """, (UUID(target),))
            assert row.rowcount == 1
        owner.call(revoke + "load", {}, expected=(404,))
        with patch.object(smtp, "send", wraps=smtp.send) as sent:
            mail.tick(profile, now=waiting["due"])
            assert not sent.called and stored(profile, target) is None
        preview.logout(owner)
    mail.tick(profile, now=result["expires"])
    assert stored(profile, pid) is None
    print("PASS revoked owner blocked before retry and expired mailbox removed", flush=True)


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
                verify_consent(profile)
                background(profile)
                run_paused(profile)
                durable_retry(profile)
    except preview.probe.Blocked as exc:
        print("BLOCKED", exc)
        return 1
    except Exception as exc:
        # Log assertion locations only. No inbox contents, codes or account data.
        frame, lines = exc.__traceback__, []
        while frame:
            if frame.tb_frame.f_code.co_filename == __file__:
                lines.append(str(frame.tb_lineno))
            frame = frame.tb_next
        print("FAILED", type(exc).__name__, "verify_weekly_mail.py", " -> ".join(lines))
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
