"""Public synthetic consent, event selection, privacy and durable retry checks."""

from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException

from backend.local_tables import weekly_mail as mail, weekly_smtp

PROFILE = SimpleNamespace(signing="weekly-mail-test-only")
SCOPE = "test-scope"
T = 1_800_000_000
REPORT = mail.sample_report()
END = REPORT["end"]


def prefs(**override):
    doc = mail.empty()
    doc.update(verified=True, reports=True, alerts=True, reminders=True, details=True,
               version="a"*32, expires=T+10000, lang="zh")
    doc.update(override)
    return doc


def schedule(*kinds):
    return dict(enabled=True, mode="postgres", zone="UTC", alerts=True, reports=[deepcopy(REPORT)],
                messages=[dict(id=k, kind=k, end=END) for k in kinds], lastIssue=None)


def event(doc, *kinds):
    current = schedule(*kinds)
    mail._events(doc, schedule(), current, T)
    return current


def attempt(doc, current=None):
    job = doc["queue"][0]
    job.update(tries=job["tries"]+1, sending=True)
    mail.attempt(PROFILE, SCOPE, doc, job, current, job["due"])


class MailTests(TestCase):
    def test_rejects_recipient_content_injection_and_coerced_flags(self):
        settings = dict(version="d"*32, lang="zh", **dict.fromkeys(mail.PREFS, True))
        mail.validate("save", settings)
        for changes in ({"to": "user@example.invalid"}, {"subject": "custom"}, {"lang": "xx"},
                        {"details": 1}, {"alerts": "false"}, {"reminders": None}, {"version": ""}):
            with self.subTest(changes=changes), self.assertRaises(HTTPException):
                mail.validate("save", settings | changes)
        for op, params in (("load", {"email": ""}), ("issue", {"version": "", "lang": ["en"]}),
                           ("dispatch", {}), ("verify", dict(version="a"*32, code="１２３４５６"))):
            with self.assertRaises(HTTPException):
                mail.validate(op, params)

    def test_project_scoped_address_and_code_are_not_login_credentials(self):
        doc = mail.empty()
        mail.edit(PROFILE, SCOPE, doc, "issue", dict(version="", lang="zh"), T)
        pub = mail._public(PROFILE, SCOPE, doc, None, T)
        self.assertNotEqual(pub["address"], mail.address(PROFILE, "different"))
        self.assertNotIn("nonce", pub)
        self.assertNotIn("queue", pub)
        self.assertFalse(pub["verified"])
        self.assertTrue(pub["pending"])
        self.assertFalse(any(pub[key] for key in mail.PREFS))
        self.assertNotIn("code", doc["queue"][0])
        code = mail._code(PROFILE, SCOPE, doc["nonce"])
        attempt(doc)
        self.assertIn(code, doc["messages"][0]["plain"])
        v = doc["version"]
        mail.edit(PROFILE, SCOPE, doc, "verify", dict(version=v, code=code), T+1)
        self.assertTrue(doc["verified"])
        self.assertEqual(doc["messages"], [])
        with self.assertRaises(HTTPException):
            mail.edit(PROFILE, SCOPE, doc, "verify", dict(version=v, code=code), T+2)

    def test_reissue_rotates_nonce_but_not_failure_count_or_retention(self):
        doc = mail.empty()
        mail.edit(PROFILE, SCOPE, doc, "issue", dict(version="", lang="en"), T)
        nonce, expires = doc["nonce"], doc["expires"]
        wrong = "000001" if mail._code(PROFILE, SCOPE, nonce) == "000000" else "000000"
        self.assertEqual(mail.edit(PROFILE, SCOPE, doc, "verify",
                                   dict(version=doc["version"], code=wrong), T+1), 422)
        mail.edit(PROFILE, SCOPE, doc, "issue", dict(version=doc["version"], lang="en"), T+60)
        self.assertNotEqual(nonce, doc["nonce"])
        self.assertEqual(doc["expires"], expires)
        self.assertEqual(doc["failures"], 1)
        self.assertEqual(len(doc["queue"]), 1)

    def test_registered_alert_and_report_are_combined_without_repeat(self):
        doc = prefs()
        current = event(doc, "report", "risk")
        mail._events(doc, current, current, T+1)
        job, = doc["queue"]
        self.assertTrue(job["alert"])
        attempt(doc, current)
        msg, = doc["messages"]
        self.assertEqual(msg["kind"], "report")
        self.assertIn("风险", msg["subject"])
        self.assertIn("Cloud Tote", msg["html"])
        self.assertIn("861.00", msg["plain"])
        self.assertEqual(doc["delivery"], "sent")

    def test_only_risk_does_not_disclose_other_products(self):
        doc = prefs(reports=False)
        current = event(doc, "report", "risk")
        attempt(doc, current)
        msg, = doc["messages"]
        self.assertEqual(msg["kind"], "risk")
        for mime in ("plain", "html"):
            self.assertIn("Cloud Tote", msg[mime])
            self.assertNotIn("Day Pack", msg[mime])

    def test_all_off_and_private_summary(self):
        doc = prefs(**dict.fromkeys(mail.PREFS, False))
        event(doc, *mail.KINDS)
        self.assertFalse(doc["queue"])
        mail.enqueue(doc, "sample", T)
        attempt(doc)
        self.assertNotIn("Cloud Tote", str(doc["messages"]))
        self.assertNotIn("861.00", str(doc["messages"]))

    def test_cancel_if_event_access_or_scope_changed(self):
        for change in ({"messages": []}, {"enabled": False}, {"reports": []},
                       {"lastIssue": "incomplete"}, {"alerts": False}):
            with self.subTest(change=change):
                doc = prefs()
                current = event(doc, "report", "risk") | change
                with patch.object(weekly_smtp, "send") as send:
                    attempt(doc, current)
                    send.assert_not_called()
                self.assertFalse(doc["queue"])

    def test_recovery_and_data_delays_must_still_be_current(self):
        doc = prefs()
        current = event(doc, "recovered")
        attempt(doc, current)
        self.assertFalse(doc["messages"])
        current = event(doc, "stale")
        attempt(doc, current)
        self.assertFalse(doc["messages"])
        current = event(doc, "incomplete")
        current["lastIssue"] = "incomplete"
        attempt(doc, current)
        self.assertIn("补齐", doc["messages"][0]["subject"])

    def test_no_automatic_retry_for_unknown_or_permanent_failure(self):
        for code in ("unknown", "permanent"):
            doc = prefs()
            mail.enqueue(doc, "sample", T)
            with patch.object(weekly_smtp, "send", side_effect=weekly_smtp.DeliveryError(code)):
                attempt(doc)
            self.assertEqual(doc["delivery"], "unknown" if code == "unknown" else "failed")
            self.assertFalse(doc["queue"])
            self.assertFalse(doc["messages"])

    def test_transient_rejections_back_off_and_stop_with_same_id(self):
        doc = prefs()
        mail.enqueue(doc, "sample", T)
        with patch.object(weekly_smtp, "send", side_effect=weekly_smtp.DeliveryError("retry")) as send:
            for seconds in (0, 60, 360):
                self.assertEqual(mail._wake(doc), T+seconds)
                attempt(doc)
            self.assertEqual(send.call_count, 3)
            self.assertEqual(len({call.args[1] for call in send.call_args_list}), 1)
        self.assertFalse(doc["queue"])
        self.assertEqual(doc["delivery"], "failed")

    def test_new_mailbox_only_keeps_recent_synthetic_messages(self):
        doc = prefs()
        for i in range(mail.MAX_INBOX+1):
            mail.enqueue(doc, "sample", T+i)
            attempt(doc)
        self.assertEqual(len(doc["messages"]), mail.MAX_INBOX)
        self.assertEqual(doc["messages"][-1]["at"], T+1)
