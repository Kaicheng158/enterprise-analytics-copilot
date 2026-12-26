"""Public, synthetic MON-02 and ACT-03 examples. No login or network required."""

from copy import deepcopy
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from backend.local_tables import weekly, weekly_journal as journal
from backend.local_tables.reader import Stop
from backend.local_tables.weekly_journal_routes import decode, version_of
from scripts.studio_preview import sample_files
from scripts.verify_weekly import CHOICE


def clock(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=ZoneInfo(CHOICE["zone"])).timestamp())


NOW = clock("2026-03-16T10:00")
DECISION = clock("2026-03-09T10:00")
ACTION = dict(product="dev-005", choice="accept", owner="ops", reason="verify refunds",
              plan="", target="280", action="reconciled", date="2026-03-11", proof="ref-2",
              factors="stock level")
KEY = "synthetic-scope"


class JournalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.csv"
        base, self.third = sample_files()
        self.path.write_bytes(base)
        self.source = weekly.diagnose(self.path, "evidence", **CHOICE)
        digest = sha256(base).hexdigest()
        self.source.update(revision=digest[:12], sourceSHA256=digest)
        self.doc = journal.start(self.source, KEY, DECISION)
        self.opts = dict(rule=weekly.RULE, zone=CHOICE["zone"], basis="gross",
                         currency="CNY", nextAsOf="2026-03-16T10:00")

    def view(self, doc, now=NOW):
        return journal.public("v", NOW + 100, doc, now)

    def review(self, doc, data=None):
        data = data or self.third
        self.path.write_bytes(data)
        choices = journal.next_options(doc, self.opts, KEY, NOW)
        result = weekly.followup(self.path, **choices)
        return journal.append_week(doc, result, data, NOW)[0]

    def test_separate_scope_no_source_no_keys_and_keyed_duplicates(self):
        self.assertEqual(len(self.doc["ids"]), 84)
        second = journal.start(self.source, "different", NOW)
        self.assertFalse(set(second["ids"]) & set(self.doc["ids"]))
        self.assertEqual(set(self.doc), {"source", "ids", "baseline", "reports", "records"})
        view = self.view(self.review(self.doc))
        self.assertFalse({"source", "ids"} & view.keys())
        self.assertNotIn("digest", view["reports"][0])
        self.assertFalse({"sheet", "ticket", "excluded", "headers", "records", "receipt"}
                         & self.doc["baseline"].keys())
        with self.assertRaisesRegex(Stop, "duplicate"):
            self.review(self.doc, self.third.replace(b"next-5-0,", b"  5/1  ,", 1))

    def test_scope_drift_and_new_rule_allow_erase_only(self):
        for k, v in (("rule", "next"), ("basis", "net"), ("currency", "USD"), ("zone", "UTC")):
            with self.subTest(field=k), self.assertRaises(HTTPException) as exc:
                journal.next_options(self.doc, self.opts | {k: v}, KEY, NOW)
            self.assertEqual(exc.exception.detail, "weekly_rule")
        self.doc["baseline"]["rule"] = "old"
        view = self.view(self.doc)
        self.assertTrue(view["incompatible"])
        self.assertEqual((view["version"], view["baseline"], view["reports"], view["records"]),
                         ("v", None, [], []))
        with self.assertRaises(HTTPException):
            journal.append_record(self.doc, ACTION, NOW)

    def test_prevent_incomplete_baseline_and_wrong_observation_period(self):
        altered = deepcopy(self.source)
        altered["items"][-1]["weeks"][1]["days"] = 6
        with self.assertRaisesRegex(Stop, "coverage"):
            journal.start(altered, KEY, NOW)
        with self.assertRaisesRegex(Stop, "period"):
            journal.start(self.source | {"asOf": "2026-03-16T00:00"}, KEY, NOW)
        for action in (lambda: journal.start(self.source, KEY, DECISION - 1),
                       lambda: journal.next_options(self.doc, self.opts, KEY, NOW - 1)):
            with self.assertRaises(HTTPException) as exc:
                action()
            self.assertEqual(exc.exception.detail, "weekly_early")
        with self.assertRaisesRegex(Stop, "period"):
            self.review(self.doc, self.third.replace(b"2026-03-09", b"2026-03-02"))

    def test_invalid_action_or_unverified_finding_cannot_enter_history(self):
        for patch in ({"product": "dev-002"}, {"product": "other"}, {"action": ""}, {"proof": " "},
                      {"date": "2026-03-08"}, {"date": "2026-03-16"}, {"date": "2026-02-30"},
                      {"factors": ""}, {"choice": "modify"}, {"choice": "defer"}, {"plan": "hidden"},
                      {"owner": "x"*33}, {"reason": "x\x00"}, {"target": "1.001"}, {"target": False}):
            with self.subTest(patch=patch), self.assertRaises(HTTPException):
                journal.append_record(self.doc, ACTION | patch, NOW)
        with self.assertRaises(HTTPException):
            journal.append_record(self.doc, ACTION, DECISION)
        self.assertEqual(self.doc["records"], [])

    def test_declined_or_not_executed_never_marks_a_target(self):
        for choice in ("reject", "defer", "accept", "modify"):
            item = dict(ACTION, choice=choice, action="", proof="", date="", factors="",
                        plan="test demand" if choice == "modify" else "")
            doc = journal.append_record(self.doc, item, DECISION)
            record = self.view(self.review(doc))["records"][0]
            self.assertEqual((record["status"], record["delta"], record["met"]), ("unexecuted", None, None))

    def test_gap_corrected_and_replay_preserves_prior_result(self):
        doc = journal.append_record(self.doc, ACTION, clock("2026-03-15T23:59"))
        first = self.review(doc, self.third.replace(b",1960,CNY", b",,CNY", 1))
        view = self.view(first)
        self.assertEqual(view["reports"][0]["nextGaps"], [
            dict(row=37, date="2026-03-09", product="dev-005", column="G", field="NetVariableCost",
                 reason="missing_cost")])
        record = view["records"][0]
        self.assertEqual((record["status"], record["delta"], record["met"]), ("insufficient", None, None))
        corrected = self.review(first)
        self.assertEqual(self.view(corrected)["reports"][:1], view["reports"])
        self.assertEqual(self.review(corrected), corrected)
        before = self.view(corrected, clock("2026-03-15T23:59"))["records"][0]
        self.assertEqual((before["status"], before["delta"], before["met"]), ("pending", None, None))
        final = self.view(corrected)["records"][0]
        self.assertEqual((final["status"], final["delta"], final["met"]), ("observed", "630.50", True))

    def test_edits_are_versioned_and_hindsight_does_not_create_success(self):
        first = journal.append_record(self.doc, ACTION, NOW)
        self.assertEqual(journal.append_record(first, dict(ACTION, target="280.0"), NOW+1), first)
        updated = journal.append_record(self.review(first), dict(ACTION, target="1"), NOW+1)
        previous, current = self.view(updated)["records"]
        self.assertEqual(previous["status"], "superseded")
        self.assertEqual(previous["target"], "280.00")
        self.assertTrue(current["afterReport"])
        self.assertIsNone(current["met"])
        self.assertEqual(current["delta"], "630.50")
        self.assertEqual(first["records"][0]["target"], "280.00")

    def test_target_deadline_uses_business_midnight_not_the_upload_time(self):
        for stamp, late, met in (("2026-03-15T23:59", False, True), ("2026-03-16T00:00", True, None)):
            with self.subTest(stamp=stamp):
                doc = journal.append_record(self.doc, ACTION, clock(stamp))
                view = self.view(self.review(doc))["records"][0]
                self.assertEqual((view["late"], view["met"], view["delta"]), (late, met, "630.50"))
                self.assertFalse(view["afterReport"])
        on_time = journal.append_record(self.doc, ACTION, clock("2026-03-14T12:00"))
        lower = self.review(on_time, self.third.replace(b",1960,CNY", b",1961,CNY", 1))
        self.assertIs(self.view(lower)["records"][0]["met"], False)

    def test_replaying_an_old_batch_discloses_its_position_without_replacing_latest(self):
        first = self.review(self.doc)
        corrected = self.review(first, self.third.replace(b",1960,CNY", b",1961,CNY", 1))
        self.path.write_bytes(self.third)
        data = weekly.followup(self.path, **journal.next_options(corrected, self.opts, KEY, NOW))
        self.assertEqual(journal.append_week(first, data, self.third, NOW), (first, None))
        self.assertEqual(journal.append_week(corrected, data, self.third, NOW), (corrected, 1))

    def test_unknown_baseline_amount_not_zero_and_negative_base_valid(self):
        self.source["items"][-1]["weeks"][-1]["contribution"] = None
        baseline = journal.start(self.source, KEY, NOW)
        row = self.review(baseline)["reports"][0]["items"][-1]
        self.assertIsNone(row["delta"])
        self.assertEqual(journal.delta("-9999999999999999.98", "9999999999999999.99"), "19999999999999999.97")

    def test_bounded_history_never_discards_an_older_revision(self):
        doc = self.doc
        for i in range(12):
            doc = self.review(doc, self.third.replace(b",1960,CNY", f",{1960+i},CNY".encode(), 1))
        self.assertEqual(self.review(doc), doc)
        with self.assertRaises(HTTPException):
            self.review(doc, self.third.replace(b",1960,CNY", b",2000,CNY", 1))
        self.assertEqual(len(doc["reports"]), 12)
        for i in range(60):
            doc = journal.append_record(doc, dict(ACTION, reason=str(i)), NOW)
        with self.assertRaises(HTTPException):
            journal.append_record(doc, ACTION, NOW)
        self.assertEqual(len(doc["records"]), 60)

    def test_reject_ambiguous_or_missing_commands(self):
        for raw in (b'{"confirmed":true,"confirmed":false}', b'[]', b'null', b'\xff'):
            with self.assertRaises(Stop):
                decode(raw)
        for v in ("", "a"*31, "g"*32, "a"*33, 5, None):
            with self.assertRaises(Stop):
                version_of({"version": v})
