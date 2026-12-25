"""Development specimens. Never use these inputs as independent UAT variants."""
import asyncio
import csv
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException


from backend.local_tables import routes, weekly, weekly_routes
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook


OPTIONS = dict(basis="gross", zone="Australia/Melbourne", asOf="2026-01-12T09:00")


def practice(n=6):
    data = [weekly.HEADERS.copy()]
    for i in range(n):
        for j in range(14):
            day = date(2025, 12, 29) + timedelta(days=j)
            data.append([f"id{i}.{j}", day.isoformat(), f"sku{i:02}", "10", "200", "0", "120",
                         "AUD", "2026-01-20T00:00"])
    return data


class WeeklyTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="eac-studio-tables-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.data = practice()

    def source(self, fmt="csv"):
        path = self.root / ("dev." + fmt)
        if fmt == "xlsx":
            workbook(path, [self.data])
        else:
            with path.open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerows(self.data)
        return path

    def report(self, fmt="csv", **opts):
        return weekly.diagnose(self.source(fmt), "evidence", **(OPTIONS | opts))

    def test_clear_and_84_raw_records_across_year(self):
        for fmt in ("csv", "xlsx"):
            result = self.report(fmt)
            self.assertEqual((result["start"], result["end"]), ("2025-12-29", "2026-01-11"))
            self.assertEqual((result["status"], result["findings"], result["gaps"]), ("clear", [], []))
            self.assertEqual(len(result["records"]), 84)
            self.assertEqual(result["records"][0]["values"], self.data[1])
            self.assertEqual(result["items"][0]["weeks"][1]["contribution"], "560.00")
            self.assertEqual(len(result["items"]), 6)

    def test_refund_on_settlement_date_and_cost_recovery(self):
        self.data[8][5] = "100"
        self.data[9][3:7] = ["0", "0", "120.01", "-12.02"]
        self.data[10][3:7] = ["0", "0", "0", "0"]
        for fmt in ("xlsx", "csv"):
            report = self.report(fmt)
            self.assertEqual([r["contribution"] for r in report["records"][7:10]],
                             ["-20.00", "-107.99", "0.00"])
            w0, w1 = report["items"][0]["weeks"]
            self.assertEqual((w0["contribution"], w1["contribution"]), ("560.00", "192.01"))
        self.data[8][4] = "100"
        self.data[9][4] = "-120.01"
        self.assertEqual(self.report(basis="net")["items"][0]["weeks"][1], w1 | {"sales": "779.99"})
        with self.assertRaisesRegex(Stop, "money"):
            self.report()

    def test_metric_specific_missing_data(self):
        self.data[8][3] = "101"
        self.data[8][6] = ""
        self.data[22][5] = ""
        result = self.report()
        a, b = result["items"][:2]
        self.assertEqual((a["rank"], b["rank"]), (1, 2))
        self.assertEqual(a["weeks"][1]["units"], 161)
        self.assertIsNone(a["weeks"][1]["contribution"])
        self.assertIsNone(b["weeks"][1]["contribution"])
        self.assertEqual(result["status"], "insufficient")
        self.assertEqual([g["reasons"] for g in result["gaps"]], [["cost1"], ["refund1"]])
        self.assertEqual(self.report(basis="net")["items"][1]["weeks"][1]["contribution"], "560.00")
        self.data[8] = []
        result = self.report()
        self.assertEqual(result["excluded"], [9])
        self.assertEqual(result["gaps"][0]["missingDates"], ["2026-01-05"])
        self.assertEqual(result["gaps"][1]["missingRows"], [23])
        self.assertTrue(all(x["rank"] is None for x in result["items"]))
        self.assertIsNone(result["items"][0]["weeks"][1]["units"])
        self.assertEqual(result["records"][7]["row"], 10)

    def test_deadline_order_thresholds_tie_and_cap(self):
        for i, due in enumerate(("2026-01-14T09:01", "2026-01-14T09:00", "2026-01-12T08:59",
                                 "", "2026-01-12T09:00")):
            for row in self.data[i*14+1:i*14+15]:
                row[8] = due
            row[3] = "40"  # exactly 100 units
            row[6] = str(780 + (i == 0))  # loss of 100 or 101
        result = self.report()
        self.assertEqual((result["status"], result["totalFindings"]), ("findings", 5))
        self.assertEqual([x["product"] for x in result["findings"]], ["sku04", "sku01", "sku00"])
        self.assertEqual([x["urgency"] for x in result["findings"]], ["soon", "soon", "later"])
        self.assertEqual(result["findings"][1]["impact"], "100.00")
        self.assertEqual(result["gaps"][0]["reasons"], ["deadline"])
        self.data[42][6] = "1000"
        self.data[56][6] = "1300"
        self.assertEqual(self.report()["findings"][2]["urgency"], "unknown")
        self.data[56][6] = "779.99"
        self.assertEqual(self.report()["findings"][2]["urgency"], "overdue")

    def test_opportunity_even_below_top_two(self):
        self.data[14][3] = self.data[28][3] = "45"
        self.data[42][3:5] = ["24", "300"]
        result = self.report()
        self.assertEqual(result["items"][2]["rank"], 3)
        self.assertEqual(result["findings"][0]["kind"], "opportunity")
        self.assertEqual(result["findings"][0]["impact"], "100.00")
        for field, value in ((3, "23"), (4, "299.99")):
            with self.subTest(field=field):
                self.data[42][3:5] = ["24", "300"]
                self.data[42][field] = value
                self.assertEqual(self.report()["status"], "clear")

    def test_full_cohort_100_products_and_limits(self):
        self.data = practice(100)
        self.data[-1][3:7] = ["99", "0", "0", "800"]
        self.assertEqual(self.report()["findings"][0]["product"], "sku99")
        self.data = practice(101)
        with self.assertRaisesRegex(Stop, "limit"):
            self.report()

    def test_stop_instead_of_guessing(self):
        for field, value, error in ((0, "id0.0", "duplicate"), (1, "2025-12-29", "grain"),
                                    (1, "2026-01-12", "date"), (3, "-1", "grain"),
                                    (4, "1.003", "money"), (5, "-10", "money"),
                                    (7, "USD", "currency"), (8, "", "deadline")):
            with self.subTest(field=field, value=value):
                self.data = practice()
                self.data[2][field] = value
                with self.assertRaisesRegex(Stop, error):
                    self.report()
        for as_of, error in (("2026-01-11T23:59", "confirm"), ("2026-10-04T02:30", "deadline"),
                             ("2026-04-05T02:30", "deadline")):
            self.data = practice()
            with self.assertRaisesRegex(Stop, error):
                self.report(asOf=as_of)
        self.data[0][4] = "ListPrice"
        with self.assertRaisesRegex(Stop, "schema"):
            self.report()

    def test_excel_serial_and_preserve_values(self):
        self.data[1][1] = str((date(2025, 12, 29) - date(1899, 12, 30)).days)
        self.data[1][2] = " sku00 "
        self.assertEqual(self.report("xlsx")["records"][0]["values"], self.data[1])
        with self.assertRaisesRegex(Stop, "date"):
            self.report()

    def api(self):
        project = uuid4()
        app = FastAPI()
        profile = SimpleNamespace(root=self.root, signing=uuid4().hex)
        user = SimpleNamespace(user_id=uuid4(), session_id=uuid4())
        access = SimpleNamespace(authorization_version=1)

        def writer(token, csrf):
            if token != "session" or csrf != "confirmed":
                raise HTTPException(403)
            return user

        ds = SimpleNamespace(get_project=lambda *_: access)
        routes.mount(app, ds, "auth", self.fail, writer, profile)
        self.addCleanup(app.router.on_shutdown[-1])

        def request(op, opts, body, pid=project, csrf="confirmed", fmt="csv"):
            path = f"/product-api/v2/projects/{pid}/tables/weekly/{fmt}/{op}"
            headers = [(b"content-type", b"application/octet-stream"), (b"cookie", b"auth=session"),
                       (b"x-weekly", json.dumps(opts).encode()), (b"x-csrf-token", csrf.encode())]
            scope = dict(type="http", method="POST", path=path, headers=headers, query_string=b"")
            messages = []

            async def receive():
                return dict(type="http.request", body=body, more_body=False)

            async def send(message):
                messages.append(message)

            asyncio.run(app(scope, receive, send))
            response, content = messages
            return SimpleNamespace(status_code=response["status"], text=content["body"].decode(),
                                   headers={k.decode(): v.decode() for k, v in response["headers"]},
                                   json=lambda: json.loads(content["body"]))
        return request, access

    def test_signed_replay_raw_evidence_and_export(self):
        post, access = self.api()
        for fmt in ("csv", "xlsx"):
            body = self.source(fmt).read_bytes()
            inspect = post("inspect", {}, body, fmt=fmt)
            self.assertEqual(inspect.status_code, 200, inspect.text[:120])
            scope = inspect.json()
            self.assertNotIn("items", scope)
            opts = dict(OPTIONS, ticket=scope["ticket"], until=scope["until"], confirmed=True)
            reply = post("check", opts, body, fmt=fmt)
            self.assertEqual(reply.status_code, 200, reply.text[:120])
            summary = reply.json()
            self.assertNotIn("records", summary)
            proof = opts | {"receipt": summary["receipt"]}
            evidence = post("evidence", proof, body, fmt=fmt)
            self.assertEqual(evidence.status_code, 200, evidence.text[:120])
            self.assertIn("no-store", evidence.headers["cache-control"])
            full = evidence.json()
            self.assertEqual({k: full[k] for k in summary}, summary)
            self.assertEqual(full["sourceSHA256"][:12], scope["revision"])
            for item in full["items"]:
                for index, w in enumerate(item["weeks"]):
                    rows = [r for r in full["records"] if r["week"] == index and r["product"] == item["product"]]
                    self.assertEqual(len(rows), 7)
                    raw = [self.data[r["row"]-1] for r in rows]
                    self.assertEqual(raw, [r["values"] for r in rows])
                    self.assertEqual(sum(Decimal(v[4])-Decimal(v[5])-Decimal(v[6]) for v in raw),
                                     Decimal(w["contribution"]))
            self.assertEqual(post("evidence", proof | {"basis": "net"}, body, fmt=fmt).status_code, 409)
            access.authorization_version += 1
            self.assertEqual(post("evidence", proof, body, fmt=fmt).status_code, 409)

    def test_consent_and_revocation(self):
        post, access = self.api()
        body = self.source().read_bytes()
        self.assertEqual(post("inspect", {}, body, csrf="wrong").status_code, 403)
        scope = post("inspect", {}, body).json()
        opts = dict(OPTIONS, ticket=scope["ticket"], until=scope["until"], confirmed=True)
        for extra in ({"confirmed": 1}, {"basis": "unknown"}, {"extra": True}, {"until": True}):
            self.assertEqual(post("check", opts | extra, body).status_code, 422)
        self.assertEqual(post("check", opts, body + b"\n").status_code, 409)
        self.assertEqual(post("check", opts, body, pid=uuid4()).status_code, 409)
        with patch.object(weekly_routes.time, "time", return_value=scope["until"]):
            self.assertEqual(post("check", opts, body).status_code, 410)
        real = weekly_routes.analyze

        def revoke(*args):
            result = real(*args)
            access.authorization_version += 1
            return result

        with patch.object(weekly_routes, "analyze", revoke):
            changed = post("check", opts, body)
            self.assertEqual(changed.status_code, 409)
            self.assertNotIn("sku", changed.text)
        self.assertFalse(list((self.root / "tables").iterdir()))

    def test_rehearsal_rejects_shifted_rows_false_alarms_and_wrong_cents(self):
        from copy import deepcopy
        from scripts.verify_weekly import specimen, verify, CHOICE

        data = specimen(6, "clear")
        self.data = [weekly.HEADERS, *data]
        report = self.report(**CHOICE)
        verify(data, report, [], "clear")
        for change in ("row", "false", "money"):
            altered = deepcopy(report)
            if change == "row":
                altered["records"][0]["row"] += 1
            if change == "false":
                altered["totalFindings"] += 1
            if change == "money":
                altered["items"][0]["weeks"][1]["contribution"] = "139.99"
            with self.subTest(change=change), self.assertRaises(AssertionError):
                verify(data, altered, [], "clear")

    def test_single_worker_rejects_overlap_and_recovers(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        post, _ = self.api()
        body = self.source().read_bytes()
        started, proceed = Event(), Event()
        real = weekly_routes.analyze

        def delayed(*args):
            started.set()
            self.assertTrue(proceed.wait(5))
            return real(*args)

        with patch.object(weekly_routes, "analyze", delayed), ThreadPoolExecutor(1) as pool:
            running = pool.submit(post, "inspect", {}, body)
            try:
                self.assertTrue(started.wait(5))
                second = post("inspect", {}, body)
                self.assertEqual(second.status_code, 503)
                self.assertEqual(second.json()["detail"], "weekly_busy")
            finally:
                proceed.set()
            self.assertEqual(running.result().status_code, 200)
        self.assertEqual(post("inspect", {}, body).status_code, 200)

    def test_hard_limits_no_source_echo_and_recovery(self):
        post, _ = self.api()
        self.assertEqual(post("inspect", {}, b"a"*(weekly.LIMIT+1)).status_code, 413)
        malformed = post("inspect", {}, b"private-header\nprivate-row\n")
        self.assertEqual(malformed.json()["detail"], "weekly_schema")
        self.assertNotIn("private", malformed.text)
        body = self.source().read_bytes()
        with patch.object(weekly_routes, "isolated_result", side_effect=Stop("resource")):
            self.assertEqual(post("inspect", {}, body).status_code, 503)
        self.assertEqual(post("inspect", {}, body).status_code, 200)
