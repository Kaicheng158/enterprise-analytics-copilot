"""Public synthetic development cases. No network, no real data, no provider."""

from datetime import datetime, timedelta
from unittest import TestCase

from fastapi import HTTPException

from backend.local_tables import weekly_feed as feed, weekly_mail, weekly_monitor as mon
from tests.test_weekly_mail import prefs
from tests.test_weekly_feed import periods

T = int(datetime.fromisoformat("2026-01-19T13:00:00+00:00").timestamp())
WEEK = 7 * 86400
PLAN = dict(product="Cloud Tote", end="2026-01-18", version="a"*32, confirmed=True)
SAVE = dict(mode="postgres", zone="UTC", time="09:00", alerts=True, confirmed=True, version="")


def initial():
    doc = mon.change(None, "save", SAVE, T, None)
    return mon.change(doc, "run", {}, T, lambda end: feed._report(list(periods(end)), end))


def plan(doc=None):
    return mon.change(doc or initial(), "track", PLAN, T, None)


def tick(doc, now=T+WEEK, *, before=-21000, actual=-21000, units=140):
    def source(end):
        rows = list(periods(end))
        rows[0][-1] = before
        rows[3][-1] = actual
        rows[3][-3] = units
        return feed._report(rows, end, tracked=mon.weekly_actions.due(doc, end.isoformat()))

    return mon.change(doc, "tick", {}, now, source)


class WeeklyDecisionTests(TestCase):
    def test_typed_consent_and_existing_signed_findings_only(self):
        mon.validate("track", PLAN)
        mon.validate("execute", dict(PLAN, factor="returns"))
        mon.validate("forget", PLAN)
        for overrides in ({"version": ""}, {"confirmed": 1}, {"currency": "CAD"}, {"baseline": 11},
                          {"product": []}, {"end": False}, {"factor": "other"}, {"proof": "tag"}):
            with self.subTest(overrides=overrides), self.assertRaises(HTTPException):
                mon.validate("track", dict(PLAN, **overrides))
        for factor in ([], 0, None, "other"):
            with self.assertRaises(HTTPException):
                mon.validate("execute", dict(PLAN, factor=factor))
        for overrides in ({"end": "2026-01-11"}, {"product": "City Sling"}):
            with self.assertRaises(HTTPException):
                mon.change(initial(), "track", dict(PLAN, **overrides), T, None)
        with self.assertRaises(HTTPException):
            mon.change(initial(), "track", PLAN, T+WEEK, None)

    def test_no_silent_execution_or_grant_extension(self):
        doc = initial()
        new = plan(doc)
        self.assertEqual(new["nextAt"], doc["nextAt"])
        self.assertEqual(new["expires"], doc["expires"])
        self.assertFalse(new["actions"][0]["execution"])
        self.assertEqual(new["actions"][0]["reviewEnd"], "2026-01-25")
        with self.assertRaises(HTTPException):
            plan(new)
        done = mon.change(new, "execute", dict(PLAN, factor="price"), T+60, None)
        self.assertEqual(done["actions"][0]["execution"], {"factor": "price", "at": T+60})
        for now in (T-1, T+WEEK):
            with self.assertRaises(HTTPException):
                mon.change(new, "execute", dict(PLAN, factor="price"), now, None)
        with self.assertRaises(HTTPException):
            mon.change(done, "execute", dict(PLAN, factor="price"), T+120, None)

    def test_tracking_requires_a_scheduled_run_after_the_review_sunday_and_before_expiry(self):
        # The upcoming Sunday is still in progress when a Sunday job fires.
        for day in range(7):
            due = T + WEEK + day*86400 - 4*3600
            doc = mon.change(initial(), "save", dict(SAVE, weekday=day), T, None)
            doc["expires"] = due
            with self.subTest(day=day), self.assertRaises(HTTPException):
                plan(doc)
            doc["expires"] = due + 1
            tracked = plan(doc)
            self.assertEqual(tracked["actions"][0]["reviewEnd"], "2026-01-25")
            moved = mon.change(tracked, "save", dict(SAVE, weekday=day, time="08:59"), T+1, None)
            self.assertEqual(moved["actions"], tracked["actions"])
            reviewed = tick(moved, now=due-60)
            self.assertEqual(reviewed["actions"][0]["status"], "observed")

    def test_review_uses_full_product_point_even_when_risk_disappears(self):
        first = tick(plan(), actual=10001, units=10)
        obs, = first["actions"]
        self.assertEqual(obs["status"], "observed")
        self.assertEqual(obs["delta"], "310.01")
        self.assertEqual(obs["observed"], dict(units=10, contribution="100.01"))
        self.assertIsNone(obs["execution"])
        self.assertNotIn("reviewEvidence", str(first))
        self.assertNotIn(PLAN["product"], str(first["reports"][0]["findings"]))
        again = tick(first, T+WEEK+50, actual=10001, units=10)
        self.assertEqual(again["messages"], first["messages"])
        self.assertEqual(again["reports"], first["reports"])
        self.assertEqual(sum(m["kind"] == "review" for m in first["messages"]), 1)

    def test_stale_missing_and_skipped_weeks_never_imply_recovery(self):
        def missing(_):
            raise feed.FeedError("stale")
        failed = mon.change(plan(), "tick", {}, T+WEEK, missing)
        item, = failed["actions"]
        self.assertEqual(item["status"], "insufficient")
        self.assertIsNone(item["delta"])
        self.assertNotIn("recovered", str(failed))
        self.assertEqual(tick(failed)["actions"][0]["delta"], "0.00")
        for old in (failed, plan()):
            skipped = tick(old, T+2*WEEK)
            self.assertEqual(skipped["actions"][0]["status"], "missed")
            self.assertIsNone(skipped["actions"][0]["delta"])
            self.assertEqual(sum(m["kind"] == "review" for m in skipped["messages"]), 1)

    def test_changed_input_preserves_original_evidence_and_suppresses_delta(self):
        bad = tick(plan(), before=-21001)
        self.assertEqual(bad["actions"][0]["status"], "changed")
        self.assertIsNone(bad["actions"][0]["delta"])
        first = tick(plan(), actual=-12500)
        changed = tick(first, T+WEEK+10, actual=-12501)
        item, = changed["actions"]
        self.assertEqual(item["observed"]["contribution"], "-125.00")
        self.assertEqual(item["status"], "changed")
        self.assertIsNone(item["delta"])
        self.assertEqual(tick(changed, T+2*WEEK)["actions"], changed["actions"])

    def test_in_week_revision_blocks_execution_against_replaced_finding(self):
        changed = tick(plan(), now=T+60, actual=-16000)
        self.assertEqual(changed["actions"][0]["status"], "changed")
        self.assertEqual(changed["actions"][0]["baseline"]["contribution"], "-210.00")
        with self.assertRaises(HTTPException):
            mon.change(changed, "execute", dict(PLAN, factor="unknown"), T+120, None)

    def test_expiry_pause_calendar_and_individual_withdrawal(self):
        early = initial()
        early["expires"] = early["nextAt"]
        with self.assertRaises(HTTPException):
            plan(early)
        paused = mon.change(plan(), "pause", {}, T+1, None)
        with self.assertRaises(HTTPException):
            mon.change(paused, "execute", dict(PLAN, factor="price"), T+2, None)
        self.assertEqual(mon.change(paused, "forget", PLAN, T+2, None)["actions"], [])
        reset = mon.change(plan(), "save", dict(SAVE, zone="Asia/Shanghai"), T+2, None)
        self.assertFalse(reset.get("actions"))
        doc = tick(plan())
        cleared = mon.change(doc, "forget", PLAN, T+WEEK+5, None)
        self.assertEqual(cleared["reports"], doc["reports"])
        self.assertFalse(cleared["actions"])
        self.assertFalse(any(m["kind"] == "review" for m in cleared["messages"]))

    def test_review_events_do_not_enter_the_mail_queue(self):
        doc = plan()
        reviewed = tick(doc)
        mailbox = prefs()
        weekly_mail._events(mailbox, doc, reviewed, T+WEEK)
        self.assertEqual([e["kind"] for e in mailbox["queue"]], ["report"])
        self.assertNotIn("review", str(mailbox["queue"]))
