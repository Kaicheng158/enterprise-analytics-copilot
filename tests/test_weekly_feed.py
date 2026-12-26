"""Public synthetic fixtures. Real PG grants and query execution require the isolated runtime gate."""

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock

import psycopg

from backend.local_tables import weekly, weekly_feed as feed
from backend.product_facade.studio_profile import TABLE_HOME


END = date(2026, 1, 18)


def periods(end=END):
    # Independent cent totals for a low week followed by a high week.
    for now in (False, True):
        sunday = end if now else end - timedelta(days=7)
        for product, units, sales, contribution in (
            ("Cloud Tote", 140, 245000, -21000),
            ("City Sling", 35, 70000, 31500),
            ("Day Pack", 84 if now else 56, 168000 if now else 112000, 75600 if now else 50400)
        ):
            yield [product, now, sunday, 7, 7, True, units, sales, contribution]


class WeeklyFeedTests(TestCase):
    def setUp(self):
        self.profile = SimpleNamespace(root=Path(gettempdir()).resolve() / "eac-studio-tables-12345678",
                                       connections=MagicMock())
        self.conn = self.profile.connections.return_value.__enter__.return_value

    def test_approved_fields_only_and_published_rule(self):
        self.conn.execute.return_value.fetchall.return_value = list(periods())
        report = feed.fetch(self.profile, END)
        self.assertEqual(report, dict(
            start="2026-01-05", end="2026-01-18", currency="AUD", rule="weekly-v4",
            prior=dict(units=231, sales="4270.00", contribution="609.00"),
            current=dict(units=259, sales="4830.00", contribution="861.00"),
            findings=[
                dict(product="Day Pack", kind="opportunity", impact="252.00", units=84, contribution="756.00"),
                dict(product="Cloud Tote", kind="risk", impact="210.00", units=140, contribution="-210.00"),
            ]))
        calls = self.conn.execute.call_args_list
        self.assertEqual(calls[0].args, ("SET TRANSACTION READ ONLY",))
        self.assertEqual(calls[1].args, ("SET LOCAL ROLE eac_weekly_read",))
        self.assertEqual(calls[-1].args[1], (date(2026, 1, 12), date(2026, 1, 5), END, 7))

    def test_disposable_source_matches_spreadsheet_semantics(self):
        samples = list(feed._samples(END))
        self.assertEqual(len(samples), 210)
        self.assertEqual(len({(day, name) for day, name, *_ in samples}), 210)
        with TemporaryDirectory() as tmp:
            path = Path(tmp, "demo.csv")
            with path.open("w", newline="", encoding="utf-8") as stream:
                out = csv.writer(stream)
                out.writerow(weekly.HEADERS)
                for i, (day, name, units, sales, refund, cost, code) in enumerate(samples):
                    if END - timedelta(days=13) <= day <= END:
                        out.writerow([i, day, name, units, weekly.display(sales), weekly.display(refund),
                                      weekly.display(cost), code, ""])
            file_report = weekly.diagnose(path, "check", basis="gross", zone="UTC", asOf="2026-01-19T00:00")
        report = feed._report(list(periods()), END)
        for i, key in enumerate(("prior", "current")):
            weeks = [item["weeks"][i] for item in file_report["items"]]
            self.assertEqual(sum(w["units"] for w in weeks), report[key]["units"])
            for field in ("sales", "contribution"):
                cents = sum(weekly.cents(w[field], signed=True) for w in weeks)
                self.assertEqual(weekly.display(cents), report[key][field])
        self.assertEqual([(f["product"], f["kind"], f["impact"]) for f in file_report["findings"]],
                         [(f["product"], f["kind"], f["impact"]) for f in report["findings"]])

    def test_absent_and_stale_periods_cannot_be_reported_as_clear(self):
        for rows in ([], list(periods(END - timedelta(days=7))), list(periods())[:3]):
            with self.assertRaisesRegex(feed.FeedError, "^stale$"):
                feed._report(rows, END)

    def test_one_bad_product_stops_the_entire_comparison(self):
        for index, value in ((0, "unknown"), (1, False), (2, END - timedelta(days=1)), (3, 8),
                             (4, 6), (5, False), (6, True), (7, None), (8, None)):
            rows = list(periods())
            rows[-1][index] = value
            with self.subTest(index=index), self.assertRaisesRegex(feed.FeedError, "^incomplete$"):
                feed._report(rows, END)
        rows = list(periods())
        for invalid in (rows[1:], rows + rows[:1]):
            with self.assertRaisesRegex(feed.FeedError, "^incomplete$"):
                feed._report(invalid, END)

    def test_verified_zero_is_distinct_from_incomplete(self):
        rows = list(periods())
        for row in rows:
            row[-3:] = [0, 0, 0]
        report = feed._report(rows, END)
        self.assertEqual(report["current"], dict(units=0, sales="0.00", contribution="0.00"))
        self.assertEqual(report["findings"], [])

    def test_refuse_invalid_sundays_and_persistent_profiles_before_connecting(self):
        for end in (date(2026, 1, 19), datetime(2026, 1, 18), "2026-01-18", None):
            with self.assertRaisesRegex(feed.FeedError, "^incomplete$"):
                feed.fetch(self.profile, end)
        self.profile.root = TABLE_HOME
        with self.assertRaisesRegex(feed.FeedError, "^unavailable$"):
            feed.fetch(self.profile, END)
        self.profile.connections.assert_not_called()

    def test_connection_failure_hides_database_details(self):
        self.conn.execute.side_effect = psycopg.OperationalError("private database detail")
        with self.assertRaisesRegex(feed.FeedError, "^unavailable$") as caught:
            feed.fetch(self.profile, END)
        self.assertEqual(caught.exception.code, "unavailable")
