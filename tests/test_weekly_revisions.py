"""Public date-style and correctable follow-up regressions, without model or DB calls."""
from datetime import date, timedelta
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from backend.local_tables import weekly, weekly_routes
from backend.local_tables.reader import Stop
from tests import test_weekly as fixture


def set_format(path, cell, style, value, kind="n"):
    """Make a real numeric OOXML cell, retaining both its value and declared format."""
    import re
    with ZipFile(path) as book:
        parts = {name: book.read(name) for name in book.namelist()}
    key = "xl/worksheets/t1.xml"
    xml, count = re.subn(
        rf'<c r="{cell}"[^>]*>.*?</c>',
        f'<c r="{cell}" s="1" t="{kind}"><v>{value}</v></c>',
        parts[key].decode(),
    )
    if count != 1:
        raise AssertionError("Expected one source cell")
    parts[key] = xml.encode()
    ns = "http://schemas.openxmlformats.org"
    parts["xl/styles.xml"] = (
        f'<styleSheet xmlns="{ns}/spreadsheetml/2006/main">'
        '<numFmts count="1"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>'
        '<cellXfs count="2"><xf numFmtId="0"/>'
        f'<xf numFmtId="{style}" applyNumberFormat="1"/></cellXfs></styleSheet>'
    )
    rel = "xl/_rels/workbook.xml.rels"
    parts[rel] = parts[rel].decode().replace(
        "</Relationships>", f'<Relationship Id="rStyle" Type="{ns}/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/></Relationships>')
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].decode().replace(
        "</Types>", '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
    with ZipFile(path, "w", ZIP_DEFLATED) as book:
        for name, data in parts.items():
            book.writestr(name, data)
    return path


def january_followup():
    rows = [weekly.HEADERS.copy()]
    for i in range(7):
        day = (date(2026, 1, 19) + timedelta(days=i)).isoformat()
        rows.append([f"synthetic-new-{i}", day, "A", "1", "100", "0",
                     "" if i == 3 else "11", "AUD", ""])
    return rows


class WeeklyRevisionTests(TestCase):
    def setUp(self):
        self.case = fixture.WeeklyTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.post, self.access = self.case.api()

    def test_typed_dates_do_not_issue_a_scope_or_results(self):
        for column in "DEFG":
            cell = column + "9"
            for style, value, kind in [(14, "46027", "n"), (164, "46027", "n"),
                                       (20, "0", "n"), (0, "2026-01-05T00:00:00", "d")]:
                with self.subTest(cell=cell, style=style, kind=kind):
                    path = set_format(self.case.typed_week(), cell, style, value, kind)
                    for op in ("inspect", "check", "evidence"):
                        with self.assertRaisesRegex(Stop, "^date_measure:" + cell + "$"):
                            weekly.diagnose(path, op, **fixture.JANUARY)
                    response = self.post("inspect", {}, path.read_bytes(), fmt="xlsx")
                    self.assertEqual(response.status_code, 422)
                    self.assertEqual(response.json(), {"detail": "weekly_date_measure:" + cell})

    def test_serial_is_not_a_date_without_format_and_dates_are_valid_in_date_columns(self):
        for style in (0, 1, 2):
            path = set_format(self.case.typed_week(), "G9", style, "46027")
            evidence = weekly.diagnose(path, "evidence", **fixture.JANUARY)
            self.assertEqual(evidence["records"][7]["contribution"], "-46027.00")
        for cell, style, value, kind in [
            ("B2", 14, "46027", "n"), ("B2", 164, "46027", "n"),
            ("B2", 0, "2026-01-05T00:00:00", "d"), ("I2", 22, "46042", "n"),
        ]:
            with self.subTest(cell=cell, value=value, style=style):
                path = set_format(self.case.typed_week(), cell, style, value, kind)
                report = weekly.diagnose(path, "evidence", **fixture.JANUARY)
                self.assertEqual(report["status"], "clear")
                self.assertEqual(report["records"][0]["values"][ord(cell[0])-65], value)
        for value, expected in (("46027", "-46027.00"), ("0", "0.00"), ("", None)):
            self.case.typed_week(value=value)
            csv = self.case.source()
            actual = weekly.diagnose(csv, "evidence", **fixture.JANUARY)
            self.assertEqual(actual["items"][0]["weeks"][1]["contribution"], expected)

    def test_only_numeric_field_locations_can_be_returned(self):
        for code in ("date_measure:G1", "date_measure:G2002", "date_measure:B9",
                     "date_measure:D9\n", "date_measure:F3 private", None):
            self.assertEqual(weekly.safe_error(code), "format")

    def prepare(self, fmt="xlsx", basis="gross"):
        self.case.typed_week(value="100")
        self.body = self.case.source(fmt).read_bytes()
        self.fmt = fmt
        inspected = self.post("inspect", {}, self.body, fmt=fmt).json()
        opts = dict(fixture.JANUARY, basis=basis, ticket=inspected["ticket"],
                    until=inspected["until"], confirmed=True)
        summary = self.post("check", opts, self.body, fmt=fmt).json()
        self.assertEqual(summary["items"][0]["weeks"][1]["contribution"], "-100.00")
        self.opts = dict(opts, receipt=summary["receipt"], nextFormat=fmt, split=len(self.body),
                         nextConfirmed=True, nextAsOf="2026-01-26T00:00")
        self.case.data = january_followup()

    def review(self, data, **changes):
        return self.post("followup", self.opts | changes, self.body + data, fmt=self.fmt)

    def test_missing_cell_replay_is_correctable_without_overwriting_prior_receipts(self):
        for fmt in ("csv", "xlsx"):
            with self.subTest(fmt=fmt):
                self.prepare(fmt)
                before = self.case.source(fmt).read_bytes()
                reply = self.review(before)
                self.assertEqual(reply.status_code, 200)
                self.assertNotIn("synthetic-new", reply.text)
                old = reply.json()
                self.assertIsNone(old["items"][0]["current"]["contribution"])
                self.assertEqual(old["items"][0]["current"]["units"], 7)
                self.assertEqual(old["nextGaps"], [dict(product="A", date="2026-01-22", row=5,
                    column="G", field="NetVariableCost", reason="missing_cost")])
                self.case.data[4][6] = "11"
                after = self.case.source(fmt).read_bytes()
                self.assertEqual(self.review(after, nextConfirmed=False).status_code, 422)
                denied = self.post("followup", self.opts, self.body + after, fmt=fmt, csrf="wrong")
                self.assertEqual(denied.status_code, 403)
                fixed = self.review(after).json()
                self.assertNotIn("nextGaps", fixed)
                self.assertEqual(fixed["items"][0]["current"]["contribution"], "623.00")
                for key in ("ticket", "until", "receipt", "asOf", "revision", "nextAsOf"):
                    self.assertEqual(old[key], fixed[key])
                for key in ("nextRevision", "followupReceipt"):
                    self.assertNotEqual(old[key], fixed[key])
                self.assertEqual(fixed["nextRevision"], sha256(after).hexdigest()[:12])
                self.assertEqual(self.review(before).json(), old)
                with patch.object(weekly_routes.time, "time", return_value=old["until"]):
                    self.assertEqual(self.review(after).status_code, 410)
                self.access.project_version += 1
                self.assertEqual(self.review(after).status_code, 409)

    def test_third_week_uses_real_row_positions_and_refund_basis(self):
        for basis in ("gross", "net"):
            self.prepare(basis=basis)
            self.case.data[4][5] = ""
            self.case.data.insert(2, [""] * 9)
            third = self.case.source("xlsx")
            out = self.review(third.read_bytes()).json()
            expected = [("F", "missing_refund"), ("G", "missing_cost")]
            self.assertEqual([(g["column"], g["reason"]) for g in out["nextGaps"]],
                             expected if basis == "gross" else expected[1:])
            self.assertTrue(all(g["row"] == 6 and g["date"] == "2026-01-22" for g in out["nextGaps"]))
            self.case.data[5][6] = "11"
            fixed = self.review(self.case.source("xlsx").read_bytes()).json()
            self.assertEqual(fixed["items"][0]["current"]["contribution"], None if basis == "gross" else "623.00")
            self.assertEqual("nextGaps" in fixed, basis == "gross")

    def test_third_week_styled_date_cannot_be_used_as_a_correction(self):
        self.prepare()
        self.case.data[4][6] = "11"
        for column in "DEFG":
            path = set_format(self.case.source("xlsx"), column + "5", 14, "46027")
            reply = self.review(path.read_bytes())
            self.assertEqual(reply.status_code, 422)
            self.assertEqual(reply.json(), {"detail": "weekly_date_measure:" + column + "5"})
        valid = self.review(self.case.source("xlsx").read_bytes()).json()
        self.assertEqual(valid["items"][0]["current"]["contribution"], "623.00")
