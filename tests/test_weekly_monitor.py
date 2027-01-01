"""Public synthetic weekly scheduling checks. Never read a live source or a real clock."""
from datetime import datetime
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from fastapi import HTTPException

from backend.local_tables import weekly_monitor as mon
from backend.local_tables.weekly import RULE
from backend.local_tables.weekly_feed import FeedError


def instant(text):
    return int(datetime.fromisoformat(text).timestamp())


T = instant("2026-01-05T00:00:00+00:00")
WEEK = 7 * 86400
SETTINGS = dict(version="", mode="postgres", zone="UTC", time="09:00", alerts=True, confirmed=True)


def result(end, loss=True):
    totals = dict(units=140, sales="2450.00", contribution="-210.00" if loss else "210.00")
    first = end - mon.timedelta(days=13)
    return dict(start=first.isoformat(), end=end.isoformat(), currency="AUD", prior=totals, current=totals,
                findings=[dict(kind="risk", product="Demo", impact="210.00", units=140,
                               contribution="-210.00")] if loss else [], rule=RULE)


def save(**patch):
    return mon.change(None, "save", dict(SETTINGS, **patch), T, None)


def run(old, now=T, source=result):
    return mon.change(old, "run", {}, now, source)


class WeeklyMonitorTests(TestCase):
    def test_melbourne_spring_and_autumn_keep_wall_time(self):
        for start, expected in [("2026-04-03T07:00:00Z", "2026-04-05T23:00:00Z"),
                                ("2026-10-02T07:00:00Z", "2026-10-04T22:00:00Z")]:
            self.assertEqual(mon.next_monday(instant(start), "Australia/Melbourne", "09:00"),
                             instant(expected))

    def test_local_monday_uses_latest_closed_week_and_future_deadline_only(self):
        moment = instant("2026-01-04T18:00:00Z")
        self.assertEqual(str(mon.closed_sunday(moment, "Asia/Shanghai")), "2026-01-04")
        self.assertEqual(str(mon.closed_sunday(moment, "UTC")), "2025-12-28")
        self.assertEqual(mon.next_monday(T - 1, "UTC", "00:00"), T)
        self.assertEqual(mon.next_monday(T, "UTC", "00:00"), T + WEEK)

    def test_strict_opt_in_and_no_user_source_or_arbitrary_interval(self):
        mon.validate("save", SETTINGS)
        mon.validate("load", {})
        for patch in ({"version": None}, {"confirmed": 1}, {"zone": "unknown"}, {"time": "00:60"},
                      {"time": "1:00"}, {"time": "10:00\n"}, {"mode": "manual"}, {"alerts": "yes"},
                      {"mode": "external"}, {"statement": "not allowed"}, {"url": "not allowed"},
                      {"zone": []}, {"version": 0}, {"mode": ["postgres"]}):
            with self.subTest(patch=patch), self.assertRaises(HTTPException) as err:
                mon.validate("save", dict(SETTINGS, **patch))
            self.assertEqual(err.exception.status_code, 422)
        for op, body in (("load", {"confirmed": True}), ("tick", {}), ("run", {"version": ""}),
                         ("resume", {"version": "1"*32, "time": "03:00"})):
            with self.assertRaises(HTTPException):
                mon.validate(op, body)

    def test_weekday_is_a_strict_integer_with_legacy_monday_and_no_implicit_reset(self):
        self.assertEqual(mon.empty()["weekday"], 0)
        self.assertEqual(save()["weekday"], 0)
        for invalid in (True, False, 0.0, 3.5, "2", None, [], -1, 7):
            with self.subTest(invalid=invalid), self.assertRaises(HTTPException) as err:
                mon.validate("save", dict(SETTINGS, weekday=invalid))
            self.assertEqual(err.exception.status_code, 422)
        for day in range(7):
            mon.validate("save", dict(SETTINGS, weekday=day))
            doc = save(weekday=day)
            self.assertEqual(doc["nextAt"], T + day*86400 + 9*3600)
            edited = mon.change(doc, "save", dict(SETTINGS, time="10:15"), T, None)
            self.assertEqual(edited["weekday"], day)
            self.assertEqual(edited["nextAt"], T + day*86400 + 10*3600 + 15*60)
            self.assertEqual(edited["expires"], doc["expires"])

    def test_inline_mail_is_an_explicit_save_only_with_the_existing_preference_shape(self):
        mail = dict(version="a"*32, lang="zh", reminders=True, reports=False, alerts=False, details=False)
        combined = dict(SETTINGS, weekday=3, mail=mail)
        mon.validate("save", combined)
        self.assertNotIn("mail", mon.change(None, "save", combined, T, None))
        for bad in (None, [], {}, dict(mail, address="outside@example.invalid"), dict(mail, version=""),
                    dict(mail, sample=True), dict(mail, details=1), dict(mail, lang="unknown")):
            with self.subTest(bad=bad), self.assertRaises(HTTPException) as err:
                mon.validate("save", dict(combined, mail=bad))
            self.assertEqual(err.exception.status_code, 422)
        for op in ("run", "resume", "pause", "read", "disconnect"):
            with self.subTest(op=op), self.assertRaises(HTTPException):
                mon.validate(op, {"version": "b"*32, "mail": mail})

    def test_sunday_dst_gap_shifts_only_once_and_fold_fires_only_at_first_occurrence(self):
        zone = "Australia/Melbourne"
        for start, due, next_due in (
            ("2026-10-02T00:00Z", "2026-10-03T16:30Z", "2026-10-10T15:30Z"),
            ("2026-04-03T00:00Z", "2026-04-04T15:30Z", "2026-04-11T16:30Z"),
        ):
            options = dict(SETTINGS, zone=zone, time="02:30", weekday=6)
            current = mon.change(None, "save", options, instant(start), None)
            self.assertEqual(current["nextAt"], instant(due))
            self.assertEqual(mon.change(None, "save", options, instant(due)-1, None)["nextAt"], instant(due))
            for delta in (0, 900, 3600, 7200):
                ticked = mon.change(current, "tick", {}, instant(due)+delta, result)
                self.assertEqual(ticked["nextAt"], instant(next_due))
                self.assertEqual(len(ticked["reports"]), 1)

    def test_sunday_2359_shanghai_polling_after_midnight_uses_scheduled_week(self):
        options = dict(SETTINGS, zone="Asia/Shanghai", time="23:59", weekday=6)
        current = mon.change(None, "save", options, T, None)
        self.assertEqual(current["nextAt"], instant("2026-01-11T15:59Z"))
        actual = instant("2026-01-11T16:01Z")
        ticked = mon.change(current, "tick", {}, actual, result)
        self.assertEqual(ticked["reports"][0]["end"], "2026-01-04")
        self.assertEqual(ticked["reports"][0]["at"], actual)
        self.assertEqual(ticked["nextAt"], instant("2026-01-18T15:59Z"))
        manual = run(ticked, actual+1)
        self.assertEqual(manual["reports"][0]["end"], "2026-01-11")

    def test_catch_up_uses_only_latest_elapsed_appointment_never_future_friday(self):
        initial = save(weekday=4)
        for now, period, next_due in (("2026-01-23T08:59Z", "2026-01-11", "2026-01-23T09:00Z"),
                                      ("2026-01-23T09:00Z", "2026-01-18", "2026-01-30T09:00Z")):
            query = Mock(side_effect=result)
            doc = mon.change(initial, "tick", {}, instant(now), query)
            query.assert_called_once()
            self.assertEqual(doc["reports"][0]["end"], period)
            self.assertEqual(doc["nextAt"], instant(next_due))

    def test_rescheduling_only_changes_future_periods_after_scheduled_run(self):
        for mode in ("manual", "postgres"):
            cfg = dict(SETTINGS, weekday=1, mode=mode, alerts=mode == "postgres")
            doc = mon.change(None, "save", cfg, T, None)
            sent = mon.change(doc, "tick", {}, doc["nextAt"], result)
            when = instant("2026-01-06T10:00Z")
            edited = mon.change(sent, "save", dict(cfg, weekday=5, time="17:15"), when, None)
            self.assertEqual(edited["messages"], sent["messages"])
            self.assertEqual(edited["reports"], sent["reports"])
            self.assertEqual(edited["expires"], sent["expires"])
            self.assertEqual(edited["nextAt"], instant("2026-01-17T17:15Z"))
            paused = mon.change(edited, "pause", {}, when+1, None)
            resumed = mon.change(paused, "resume", {}, when+2, None)
            self.assertEqual(resumed["nextAt"], edited["nextAt"])

    def test_manual_issues_only_one_notification_and_never_opens_a_connection(self):
        source = Mock(side_effect=AssertionError("not authorized"))
        first = run(save(mode="manual", alerts=False), source=source)
        again = run(first, T+99, source)
        self.assertEqual(again, first)
        self.assertIsNone(first["lastRead"])
        self.assertEqual(first["reports"], [])
        self.assertEqual([m["kind"] for m in first["messages"]], ["reminder"])
        self.assertFalse(first["messages"][0]["read"])
        self.assertTrue(mon.change(first, "read", {}, T, None)["messages"][0]["read"])
        self.assertFalse(first["messages"][0]["read"])
        source.assert_not_called()

    def test_save_pause_resume_never_read_or_renew(self):
        old = save()
        self.assertEqual(old["reports"], [])
        paused = mon.change(old, "pause", {}, T, None)
        self.assertIsNone(paused["nextAt"])
        with self.assertRaises(HTTPException) as err:
            run(paused)
        self.assertEqual(err.exception.status_code, 409)
        resumed = mon.change(paused, "resume", {}, T+86400, None)
        self.assertEqual(resumed["nextAt"], T + WEEK + 9*3600)
        edited = mon.change(resumed, "save", dict(SETTINGS, time="12:30"), T+4*WEEK-1, None)
        self.assertEqual(edited["expires"], T+4*WEEK)
        self.assertIsNone(edited["nextAt"])
        self.assertIsNone(mon.change(edited, "disconnect", {}, T, None))

    def test_catch_up_compares_latest_pair_and_skips_missed_notifications(self):
        late = mon.change(save(), "tick", {}, T+2*WEEK+86400, result)
        self.assertEqual([r["end"] for r in late["reports"]], ["2026-01-18"])
        self.assertEqual(late["nextAt"], T + 3*WEEK + 9*3600)
        self.assertEqual(len(late["messages"]), 2)

    def test_no_repeat_alert_on_same_risk_recover_only_on_verified_adjacent_period(self):
        first = run(save())
        same = run(first, T+10)
        self.assertEqual(same["reports"], first["reports"])
        second = run(same, T+WEEK)
        clear = lambda end: result(end, False)
        self.assertEqual([m["kind"] for m in second["messages"]], ["report", "risk", "report"])
        fixed = run(second, T+2*WEEK, clear)
        self.assertEqual(fixed["messages"][0]["kind"], "recovered")
        self.assertEqual(run(fixed, T+3*WEEK)["messages"][0]["kind"], "risk")
        self.assertEqual(run(first, T+2*WEEK, clear)["messages"][0]["kind"], "report")

    def test_missing_stale_or_unavailable_is_not_no_loss_and_read_time_is_retained(self):
        first = run(save())
        for code in ("stale", "incomplete", "unavailable", "private text"):
            invalid = Mock(side_effect=FeedError(code))
            failed = run(first, T+WEEK, invalid)
            self.assertEqual(failed["reports"], first["reports"])
            self.assertEqual(failed["lastRead"], first["lastRead"])
            self.assertEqual(failed["lastIssue"], code if code in mon.ISSUES else "unavailable")
            self.assertNotIn("private text", str(failed))
            recovered = run(failed, T+WEEK+1)
            self.assertIsNone(recovered["lastIssue"])
            self.assertIsNotNone(run(recovered, T+WEEK+2, invalid)["lastIssue"])
        for key, value in (("end","2020-01-05"), ("currency","USD"), ("rule","wrong")):
            invalid = run(first, T+WEEK, lambda end: result(end) | {key: value})
            self.assertEqual(invalid["reports"], first["reports"])
            self.assertIn(invalid["lastIssue"], mon.ISSUES)

    def test_new_mode_or_calendar_drops_history_but_editing_time_keeps_it(self):
        old = run(save())
        for patch in ({"zone": "Asia/Shanghai"}, {"mode": "manual", "alerts": False}):
            edited = mon.change(old, "save", dict(SETTINGS, **patch), T+1, None)
            self.assertEqual(edited["reports"], [])
            self.assertEqual(edited["messages"], [])
            self.assertEqual(edited["expires"], old["expires"])
        edited = mon.change(old, "save", dict(SETTINGS, time="15:00"), T+60, None)
        self.assertEqual(edited["reports"], old["reports"])
        self.assertEqual(edited["nextAt"], T+15*3600)

    def test_scheduler_never_runs_on_a_normal_project(self):
        from pathlib import Path
        profile = SimpleNamespace(root=Path("/not-a-preview"), connections=Mock())
        self.assertEqual(mon.tick(profile, now=T), 0)
        profile.connections.assert_not_called()
