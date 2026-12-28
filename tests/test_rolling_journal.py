"""Synthetic full-import acceptance through the shared decision journal."""
import csv
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi import HTTPException

from backend.local_tables import operating_import as scope
from backend.local_tables import rolling_journal as rolling, weekly_journal as journal
from scripts.verify_table_brief import workbook
from tests.test_import_adversity import digest, select


def midnight(day):
    return int(datetime.fromisoformat(f"2026-01-{day}T00:00:00+00:00").timestamp())


DECISION, NOW = midnight(19), midnight(26)
ACTION = dict(owner="ops", product="A", choice="accept", reason="test availability", plan="",
              target="623", action="restocked", date="2026-01-19", proof="test", factors="season")
DAILY = ["RecordID", "Date", "Product", "Quantity", "SalesAmount", "RefundAmount", "NetVariableCost"]
SIGNED = ["InvoiceDate", "StockCode", "Quantity", "UnitPrice"]


def daily(start, stop, cost):
    return [DAILY] + [[f"private-{day}", f"2026-01-{day:02}", "A", 1, 100, 0, cost]
                      for day in range(start, stop)]


class RollingJournal(TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="eac-rolling-test-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def read(self, rows, *, doc=None, ext="csv", **edits):
        path = self.folder / ("sales." + ext)
        if ext == "csv":
            with path.open("w", newline="", encoding="utf-8-sig") as file:
                csv.writer(file).writerows(rows)
        else:
            workbook(path, [rows])
        opt = select(path)
        opt.update(period="single" if doc else "recent", through="2026-01-25" if doc else "2026-01-18",
                   basis="net" if "UnitPrice" in rows[0] else "gross")
        opt.update(edits)
        key = dict(key="a1"*32, prior=doc["ids"] if doc else "", watch=doc["watch"] if doc else [])
        source = digest(path)
        return scope.read(path, source, opt, rolling=key), opt, source

    def review(self, doc, rows, **kwargs):
        return rolling.append_week(doc, *self.read(rows, doc=doc, **kwargs), NOW)[0]

    @staticmethod
    def public(doc):
        return journal.public("version", NOW + 1000, doc, NOW)

    def test_corrected_cost_gap_persists_history_and_no_private_tokens(self):
        for ext in ("csv", "xlsx"):
            with self.subTest(ext=ext):
                base = rolling.start(*self.read(daily(5, 19, 110), ext=ext), DECISION)
                self.assertEqual(base["baseline"]["findings"], [{"product": "A", "kind": "risk"}])
                active = journal.append_record(base, ACTION, DECISION)
                missing = daily(19, 26, 11)
                missing[4][-1] = ""
                first = self.review(active, missing, ext=ext)
                first_view = self.public(first)
                report = first_view["reports"][0]
                self.assertIn(["products", "G5", "missing"], report["gaps"])
                self.assertIn("missing", report["reasons"])
                self.assertIsNone(report["week"]["contribution"])
                self.assertEqual(first_view["records"][0]["status"], "insufficient")
                third = daily(19, 26, 11)
                fixed = self.review(first, third, ext=ext)
                self.assertEqual(fixed["records"], active["records"])
                view = self.public(fixed)
                self.assertEqual(view["reports"][:1], first_view["reports"])
                self.assertEqual(view["reports"][1]["week"]["contribution"], 62300)
                row = view["records"][0]
                self.assertEqual((row["delta"], row["met"], row["status"]), ("693.00", True, "observed"))
                self.assertEqual(rolling.append_week(fixed, *self.read(missing, doc=fixed), NOW), (fixed, 1))
                self.assertEqual(self.review(fixed, third, ext=ext), fixed)
                self.assertEqual(set(view), {"baseline", "records", "reports", "expires", "version"})
                exposed = json.dumps(view)
                for value in (base["source"], base["ids"], base["fingerprint"], base["coverage"][0],
                              first["reports"][0]["digest"], "private-", "evidence", "RecordID", "watched"):
                    self.assertNotIn(value, exposed)
                self.assertNotIn("private-", json.dumps(fixed))

    def test_signed_net_only_observed_and_deadline_is_not_retroactive(self):
        rows = [SIGNED] + [[f"2026-01-{day:02}", "A", 10, "1.25"] for day in range(5, 26)]
        rows.append(["2026-01-12", "A", -2, "1.25"])
        base = rolling.start(*self.read(rows), DECISION)
        b = base["baseline"]
        self.assertEqual((b["metric"], b["comparable"], b["weeks"][1]["net"]), ("net", True, 8500))
        self.assertIsNone(b["weeks"][1]["contribution"])
        self.assertEqual(b["findings"][0]["kind"], "risk")
        for at, met in ((NOW - 1, False), (NOW, None)):
            doc = journal.append_record(base, dict(ACTION, target="87.51"), at)
            view = self.public(self.review(doc, rows))
            self.assertEqual(view["records"][0]["delta"], "2.50")
            self.assertIs(view["records"][0]["met"], met)
            self.assertIsNone(view["reports"][0]["week"]["contribution"])
        delayed = journal.append_record(self.review(base, rows), ACTION, NOW)
        self.assertTrue(self.public(delayed)["records"][0]["afterReport"])
        self.assertIsNone(self.public(delayed)["records"][0]["met"])

    def test_missing_days_or_changed_sku_set_stop_comparison_and_keep_absent_unknown(self):
        base = rolling.start(*self.read(daily(5, 19, 10)), DECISION)
        doc = journal.append_record(base, ACTION, DECISION)
        changed = daily(19, 26, 11)
        for row in changed[1:]:
            row[2] = "B"
        for rows, reason in [(daily(19, 25, 11), "coverage"), (changed, "products")]:
            view = self.public(self.review(doc, rows))
            report = view["reports"][0]
            self.assertFalse(report["comparable"])
            self.assertIn(reason, report["reasons"])
            self.assertIsNone(report["items"][0]["delta"])
            if reason == "products":
                self.assertIsNone(report["items"][0]["weeks"][1])
            self.assertEqual(view["records"][0]["status"], "insufficient")
            self.assertIsNone(view["records"][0]["met"])

    def test_rolling_dates_context_and_legacy_boundary(self):
        rows = daily(6, 27, 11)
        source = self.read(rows, through="2026-01-19")
        with self.assertRaises(HTTPException) as raised:
            rolling.start(*source, midnight(20) - 1)
        self.assertEqual(raised.exception.detail, "weekly_early")
        base = rolling.start(*source, midnight(20))
        self.assertEqual((base["baseline"]["start"], base["baseline"]["end"]),
                         ("2026-01-06", "2026-01-19"))
        with self.assertRaises(HTTPException):
            journal.next_options(base, {}, "secret", NOW)
        with self.assertRaises(HTTPException):
            journal.append_record(base, dict(ACTION, product="hidden"), NOW)
        for changes, reason in (({"currency": "USD"}, "rule"), ({"basis": "net"}, "rule"),
                                ({"through": "2026-01-25"}, "period")):
            args = self.read(rows, doc=base, **({"through": "2026-01-26"} | changes))
            with self.assertRaises(HTTPException) as raised:
                rolling.append_week(base, *args, midnight(27))
            self.assertEqual(raised.exception.detail, "weekly_" + reason)
        args = self.read(rows, doc=base, through="2026-01-26")
        with self.assertRaises(HTTPException) as raised:
            rolling.append_week(base, *args, midnight(27) - 1)
        self.assertEqual(raised.exception.detail, "weekly_early")
        self.assertTrue(rolling.append_week(base, *args, midnight(27))[0]["reports"][0]["comparable"])
        rows[-1][0] = rows[1][0]
        duplicate = self.read(rows, doc=base, through="2026-01-26")
        self.assertIn(["products", "A22", "duplicate"], duplicate[0]["gaps"])
        with self.assertRaises(HTTPException) as raised:
            rolling.append_week(base, *duplicate, midnight(27))
        self.assertEqual(raised.exception.detail, "weekly_duplicate")

    def test_full_population_revision_identity_and_offscreen_watched_item(self):
        rows = [SIGNED] + [[f"2026-01-{day:02}", f"P{i:03}", 10 if i else (20 if 12 <= day < 19 else 1), 1]
                           for day in range(5, 26) for i in range(251)]
        doc = rolling.start(*self.read(rows), DECISION)
        self.assertEqual(doc["watch"][0], "P000")
        self.assertEqual(doc["baseline"]["weeks"][0]["items"], 251)
        first = self.review(doc, rows)
        first_report = self.public(first)["reports"][0]
        self.assertEqual(first_report["items"][0]["delta"], "-133.00")
        rows[-1][-1], rows[-2][-1] = "0.99", "1.01"
        edited = self.review(first, rows)
        second = self.public(edited)["reports"]
        self.assertEqual(len(second), 2)
        self.assertEqual(second[0]["week"], second[1]["week"])
        self.assertEqual(second[0]["items"], second[1]["items"])
        self.assertNotEqual(second[0]["revision"], second[1]["revision"])
