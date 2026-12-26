"""Synthetic adjacent weeks for the signed, stateless replay. No independent UAT data."""

from datetime import date, timedelta
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from backend.local_tables import weekly, weekly_routes
from backend.local_tables.reader import Stop
from tests import test_weekly


def next_week(count=2, offset=0):
    rows = [weekly.HEADERS.copy()]
    for product in reversed(range(count)):
        for day in reversed(range(7)):
            when = date(2026, 1, 12) + timedelta(days=day + offset)
            rows.append([f"private-{product}.{day}", when.isoformat(), f"sku{product:02}", "24",
                         "12.37", "0.10", "0.02", "AUD", "2026-01-25T12:00"])
    return rows


class FollowupTests(TestCase):
    def setUp(self):
        # Share the original ASGI harness, synthetic session, workbook writer and app mount.
        self.fixture = test_weekly.WeeklyTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.post, self.access = self.fixture.api()
        self.original = test_weekly.practice(2)
        self.original[8][6] = "140"
        self.third = next_week()

    def encode(self, rows, fmt="csv"):
        self.fixture.data = rows
        return self.fixture.source(fmt).read_bytes()

    def confirm(self, fmt="csv", next_fmt="csv", **overrides):
        self.fmt = fmt
        self.source = self.encode(self.original, fmt)
        inspected = self.post("inspect", {}, self.source, fmt=fmt).json()
        choices = test_weekly.OPTIONS | overrides
        choices.update(ticket=inspected["ticket"], until=inspected["until"], confirmed=True)
        self.summary = self.post("check", choices, self.source, fmt=fmt).json()
        self.proof = choices | dict(receipt=self.summary["receipt"])
        self.opts = self.proof | dict(nextConfirmed=True, nextFormat=next_fmt, split=len(self.source),
                                      nextAsOf="2026-01-19T00:00")

    def replay(self, changes=None, body=None, **kwargs):
        if body is None:
            body = self.source + self.encode(self.third, self.opts["nextFormat"])
        return self.post("followup", self.opts | (changes or {}), body, fmt=self.fmt, **kwargs)

    def denied(self, code, status=422, **kwargs):
        reply = self.replay(**kwargs)
        self.assertEqual(reply.status_code, status, reply.text[:100])
        self.assertEqual(reply.json(), {"detail": "weekly_" + code})

    def test_replay_keeps_receipt_and_matches_independent_totals(self):
        for fmt, next_fmt in (("csv", "xlsx"), ("xlsx", "csv")):
            with self.subTest(fmt=fmt):
                self.confirm(fmt, next_fmt)
                data = self.encode(self.third, next_fmt)
                reply = self.replay(body=self.source + data)
                self.assertEqual(reply.status_code, 200, reply.text[:100])
                self.assertIn("no-store", reply.headers["cache-control"])
                self.assertNotIn("private-", reply.text)
                out = reply.json()
                keys = ("ticket", "until", "basis", "zone", "asOf", "revision", "rule", "receipt")
                self.assertEqual({k: out[k] for k in keys}, {k: self.summary[k] for k in keys})
                self.assertEqual(set(out) - set(keys), {"nextRevision", "nextStart", "nextEnd",
                                 "nextAsOf", "nextRows", "currency", "items", "followupReceipt"})
                self.assertEqual(out["nextRevision"], sha256(data).hexdigest()[:12])
                self.assertRegex(out["followupReceipt"], r"^[a-f0-9]{64}$")
                self.assertEqual((out["nextStart"], out["nextEnd"], out["nextAsOf"], out["nextRows"],
                                  out["currency"]), ("2026-01-12", "2026-01-18",
                                                     "2026-01-19T00:00", 14, "AUD"))
                self.assertEqual([i["product"] for i in out["items"]], ["sku00", "sku01"])
                for item, old in zip(out["items"], self.summary["items"], strict=True):
                    self.assertEqual(item["baseline"], old["weeks"][1])
                    self.assertEqual(item["current"], dict(days=7, units=168, sales="86.59",
                                     refund="0.70", cost="0.14", contribution="85.75"))
                self.assertEqual(out["items"][0]["baseline"]["contribution"], "540.00")
                self.assertEqual(self.replay(body=self.source + data).json(), out)
                self.assertEqual(self.post("evidence", self.proof, self.source, fmt=fmt).status_code, 200)

    def test_full_cohort_and_large_identifier_set(self):
        self.original = test_weekly.practice(100)
        # Exercise a bounded IPC request larger than a pipe buffer.
        for row in self.original[1:]:
            row[0] = row[0].rjust(64, "品")
        self.third = next_week(100)
        self.confirm()
        reply = self.replay()
        self.assertEqual(reply.status_code, 200, reply.text[:100])
        result = reply.json()
        self.assertEqual((result["nextRows"], len(result["items"])), (700, 100))
        self.assertEqual(result["items"][-1]["product"], "sku99")
        self.third[-1][0] = self.original[-1][0]
        self.denied("duplicate")

    def test_receipt_binds_next_bytes_and_review_time(self):
        self.confirm()
        first = self.replay().json()
        self.third[1][0] = "revised"
        changed = self.replay().json()
        later = self.replay({"nextAsOf": "2026-01-19T00:01"}).json()
        self.assertEqual(first["items"], changed["items"])
        self.assertNotEqual(first["nextRevision"], changed["nextRevision"])
        self.assertEqual(len({r["followupReceipt"] for r in (first, changed, later)}), 3)
        self.denied("changed", 409, changes={"receipt": first["followupReceipt"]})

    def test_missing_values_are_unknown_and_net_does_not_deduct_refunds_twice(self):
        self.original[8][6] = ""
        self.third[1][6] = ""  # sku01 lacks cost
        self.third[8][5] = ""  # sku00 lacks refund
        self.confirm()
        a, b = self.replay().json()["items"]
        self.assertIsNone(a["baseline"]["contribution"])
        for item in (a, b):
            self.assertIsNone(item["current"]["contribution"])
            self.assertEqual(item["current"]["units"], 168)
        self.third[8][4] = "-12.37"
        self.denied("money")
        self.confirm(basis="net")
        a, b = self.replay().json()["items"]
        self.assertEqual(a["current"]["contribution"], "61.71")
        self.assertIsNone(a["current"]["refund"])
        self.assertIsNone(b["current"]["contribution"])

    def test_complete_cohort_and_unique_records_across_three_weeks(self):
        for index in (1, 8):
            with self.subTest(missing_original=index):
                self.original = test_weekly.practice(2)
                del self.original[index]
                self.confirm()
                self.denied("coverage")
        self.original = test_weekly.practice(2)
        self.confirm()
        for rows, code in ((next_week(1), "coverage"), (next_week(3), "coverage"),
                           (next_week()[:-1], "coverage"), (next_week(offset=-7), "period"),
                           (next_week(offset=7), "period")):
            self.third = rows
            with self.subTest(code=code, size=len(rows)):
                self.denied(code)
        for column, value, code in ((0, " id0.0 ", "duplicate"), (0, "id1.13", "duplicate"),
                                    (0, "private-1.5", "duplicate"), (1, "2026-01-17", "grain"),
                                    (1, "2026-01-19", "period"), (2, "sku99", "coverage")):
            self.third = next_week()
            self.third[1][column] = value
            with self.subTest(value=value):
                self.denied(code)
        self.third = next_week()
        for row in self.third[1:]:
            row[7] = "USD"
        self.denied("currency")

    def test_review_must_follow_close_and_decision_must_precede_it(self):
        self.confirm(asOf="2026-01-18T23:59")
        self.assertEqual(self.replay().status_code, 200)
        self.denied("period", changes={"nextAsOf": "2026-01-18T23:59"})
        self.denied("deadline", changes={"nextAsOf": "2026-04-05T02:30"})
        self.confirm(asOf="2026-01-19T00:00")
        self.denied("period", changes={"nextAsOf": "2026-01-20T09:00"})

    def test_limits_schema_boolean_and_explicit_consent(self):
        self.confirm()
        for bad in ({"nextConfirmed": 1}, {"confirmed": False}, {"nextFormat": "xls"},
                    {"split": True}, {"split": -1}, {"split": 0}, {"nextAsOf": 0}, {"extra": True}):
            with self.subTest(bad=bad):
                self.denied("confirm", changes=bad)
        self.denied("confirm", body=self.source)
        self.denied("limit", 413, changes={"split": weekly.LIMIT + 1})
        self.denied("limit", 413, body=self.source + b"x" * (weekly.LIMIT + 1))
        self.denied("schema", body=self.source + b"private-header\n")
        boolean = self.fixture.typed_week("G", "b").read_bytes()
        self.denied("boolean", changes={"nextFormat": "xlsx"}, body=self.source + boolean)
        self.assertEqual(self.replay().status_code, 200)

    def test_ticket_receipt_and_access_are_rechecked_before_parsing_next_file(self):
        with patch.object(weekly_routes, "RULE", "weekly-v2"):
            self.confirm()
            stale = self.proof
        self.confirm()
        # A malformed second file must not mask a stale binding or receipt.
        body = self.source + b"private-header\n"
        for bad in (stale, {"receipt": stale["receipt"]}, {"until": self.opts["until"] + 1},
                    {"split": len(self.source) - 1}, {"zone": "UTC"}, {"basis": "net"},
                    {"asOf": "2026-01-13T00:00"}):
            with self.subTest(fields=list(bad)):
                self.denied("changed", 409, body=body, changes=bad)
        self.denied("changed", 409, body=b"X" + body[1:])
        self.denied("changed", 409, pid=uuid4())
        self.assertEqual(self.replay(csrf="bad").status_code, 403)
        with patch.object(weekly_routes.time, "time", return_value=self.opts["until"]):
            self.denied("expired", 410)
        self.access.authorization_version += 1
        self.denied("changed", 409)

    def test_revocation_and_expiry_during_either_worker(self):
        analyze = weekly_routes.analyze
        for stage in ("evidence", "followup"):
            for failure in ("changed", "expired"):
                self.confirm()
                calls = []

                def interrupt(data, fmt, op, choices):
                    calls.append(op)
                    result = analyze(data, fmt, op, choices)
                    if op == stage:
                        if failure == "changed":
                            self.access.authorization_version += 1
                        else:
                            clock.return_value = self.opts["until"]
                    return result

                with self.subTest(stage=stage, failure=failure), patch.object(
                        weekly_routes.time, "time", return_value=self.opts["until"] - 1) as clock, \
                        patch.object(weekly_routes, "analyze", interrupt):
                    self.denied(failure, 409 if failure == "changed" else 410)
                    self.assertEqual(calls[-1], stage)

    def test_workers_share_one_slot_and_cleanup_after_resource_failure(self):
        self.confirm()
        run = weekly_routes.isolated_result
        paths = []

        def busy(module, path, choices, *args):
            paths.append(path)
            if choices["op"] == "followup":
                self.assertEqual(self.post("inspect", {}, self.source).json(), {"detail": "weekly_busy"})
                raise Stop("resource")
            return run(module, path, choices, *args)

        with patch.object(weekly_routes, "isolated_result", busy):
            self.denied("resource", 503)
        self.assertEqual(len(paths), 2)
        self.assertTrue(all(not path.parent.exists() for path in paths))
        self.assertEqual(self.replay().status_code, 200)
        self.assertFalse(list((self.fixture.root / "tables").iterdir()))
