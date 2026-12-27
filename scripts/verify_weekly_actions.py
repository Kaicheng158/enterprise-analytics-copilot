"""Opt-in decision review, signed CAS and a real read-only synthetic PG17 query."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from backend.local_tables import weekly_monitor
from scripts import studio_preview as preview
from scripts import verify_studio_sync as sync
from scripts.verify_weekly_journal import database
from scripts.verify_weekly_monitor import invoke, schedule


def exercise(profile):
    examples = preview.sample_files()
    email = uuid4().hex + "@example.com"
    with sync.web(profile, weekly_examples=examples):
        owner = sync.Browser(email)
        peer = owner.another(email)
        other = sync.Browser(uuid4().hex + "@example.com")
        pid = sync.project(owner, "Synthetic decisions")
        path = "/product-api/v2/projects/" + pid + "/tables/weekly-monitor/"
        # Keep Monday's tick away from real wall-clock time.
        clock = (datetime.now(timezone.utc) + timedelta(hours=3)).strftime("%H:%M")
        saved = owner.call(path + "save", schedule("postgres", clock, alerts=True))
        current = invoke(owner, path, "run", saved)
        end = current["reports"][0]["end"]
        plan = dict(product="Cloud Tote", end=end, version=current["version"], confirmed=True)
        owner.call(path + "track", dict(plan, confirmed=False), expected=(422,))
        owner.call(path + "track", dict(plan, contribution="0.00"), expected=(422,))
        owner.call(path + "track", plan, expected=(403,), headers={"X-CSRF-Token": ""})
        other.call(path + "track", plan, expected=(404,))
        tracked = owner.call(path + "track", plan)
        assert tracked["actions"][0]["baseline"]["contribution"] == "-210.00"
        assert not tracked["actions"][0]["execution"]
        peer.call(path + "track", plan, expected=(409,))
        executed = peer.call(path + "execute", dict(plan, version=tracked["version"], factor="promotion"))
        assert executed["actions"][0]["execution"]["factor"] == "promotion"
        assert executed["expires"] == current["expires"] and executed["nextAt"] == current["nextAt"]
        for client in (owner, other, peer):
            preview.logout(client)
    due = int((datetime.fromisoformat(end).replace(tzinfo=timezone.utc) + timedelta(days=8, hours=23,
                                                                                   minutes=59)).timestamp())
    assert weekly_monitor.tick(profile, now=due) == 1
    assert weekly_monitor.tick(profile, now=due) == 0
    with sync.web(profile, weekly_examples=examples):
        session = owner.another(email)
        review = session.call(path + "load", {})
        item, = review["actions"]
        assert item["status"] == "observed" and item["delta"] == "0.00"
        assert item["observed"] == {"units": 140, "contribution": "-210.00"}
        assert [m["kind"] for m in review["messages"]].count("review") == 1
        assert "reviewEvidence" not in str(review)
        assert review["expires"] == current["expires"]
        cleared = session.call(path + "forget", dict(plan, version=review["version"]))
        assert cleared["actions"] == [] and cleared["reports"] == review["reports"]
        assert not any(m["kind"] == "review" for m in cleared["messages"])
        invoke(session, path, "disconnect", cleared)
        preview.logout(session)
    print("PASS authenticated enrollment, two sessions, denied scope, PG17 background review and withdrawal")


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
    except Exception as exc:
        frame = exc.__traceback__
        lines = []
        while frame:
            if frame.tb_frame.f_code.co_filename == __file__:
                lines.append(str(frame.tb_lineno))
            frame = frame.tb_next
        print("FAILED", type(exc).__name__, "verify_weekly_actions.py", " -> ".join(lines))
        return 1
    print("PASS disposable PG17 cleanup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
