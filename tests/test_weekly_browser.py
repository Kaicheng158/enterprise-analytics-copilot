"""Local HTTP checks for the synthetic browser fixture, separate from UI sign-off."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
from threading import Thread
from unittest import TestCase

from scripts.weekly_browser import isolated_server
from tests.test_weekly import JANUARY, OPTIONS


class WeeklyBrowserTests(TestCase):
    def setUp(self):
        self.server, self.origin, paths = self.enterContext(isolated_server())
        self.samples = {path.name: path.read_bytes() for path in paths}
        worker = Thread(target=self.server.serve_forever, args=(0.05,))
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(self.server.shutdown)

    def call(self, path, body=None, opts=None, **headers):
        defaults = {"Origin": self.origin, "Content-Type": "application/octet-stream",
                    "X-Weekly": json.dumps(opts or {})}
        with closing(HTTPConnection(*self.server.server_address, timeout=35)) as conn:
            conn.request("GET" if body is None else "POST", path, body, defaults | headers)
            response = conn.getresponse()
            content = response.read()
            if response.status == 200:
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return response.status, content

    def test_only_fixed_assets_origin_and_matching_generated_bytes(self):
        for path in ("/", "/en", "/weekly.js", "/studio.css"):
            self.assertEqual(self.call(path)[0], 200)
        self.assertEqual(self.call("/../README.md")[0], 404)
        self.assertEqual(self.call("/", Host="invalid")[0], 404)
        driver = self.call("/test.js")[1]
        for data in self.samples.values():
            self.assertIn(sha256(data).hexdigest().encode(), driver)
        path = "/weekly/csv/inspect"
        data = self.samples["six.csv"]
        for body, params in [(data, {"Origin": "null"}), (data, {"Host": "invalid"}),
                             (data[:-1], {}), (self.samples["loss.xlsx"], {})]:
            self.assertEqual(self.call(path, body, **params)[0], 403)
        status, raw = self.call(path, data)
        self.assertEqual(status, 200)
        scope = json.loads(raw)
        options = dict(OPTIONS, confirmed=True, ticket=scope["ticket"], until=scope["until"])
        status, raw = self.call("/weekly/csv/check", data, options)
        self.assertEqual(status, 200)
        report = json.loads(raw)
        self.assertEqual((report["rows"], report["products"], report["status"]), (84, 6, "clear"))

    def test_inspect_recover_and_revalidate_download(self):
        def post(name, op, options=None, expected=200):
            status, content = self.call("/weekly/xlsx/" + op, self.samples[name + ".xlsx"], options)
            self.assertEqual(status, expected)
            return json.loads(content)

        self.assertEqual(post("boolean", "inspect", expected=422)["detail"], "weekly_boolean")
        scope = post("loss", "inspect")
        options = dict(JANUARY, confirmed=True, ticket=scope["ticket"], until=scope["until"])
        summary = post("loss", "check", options)
        self.assertNotIn("records", summary)
        proof = options | {"receipt": summary["receipt"]}
        data = post("loss", "evidence", proof)
        self.assertEqual(data["sourceSHA256"], sha256(self.samples["loss.xlsx"]).hexdigest())
        self.assertEqual(len(data["records"]), 14)
        self.assertEqual(data["records"][7]["contribution"], "-100.00")
        for name, status in (("zero", "clear"), ("missing", "insufficient")):
            self.assertEqual(post(name, "evidence", proof, 409)["detail"], "weekly_changed")
            scope = post(name, "inspect")
            fresh = dict(JANUARY, confirmed=True, ticket=scope["ticket"], until=scope["until"])
            self.assertEqual(post(name, "check", fresh)["status"], status)

    def test_dates_and_week_three_correction_with_original_scope(self):
        def post(op, body, opts=None, expected=200):
            code, raw = self.call("/weekly/xlsx/" + op, body, opts)
            self.assertEqual(code, expected)
            return json.loads(raw)

        for style in (14, 164):
            reply = post("inspect", self.samples[f"date-{style}.xlsx"], expected=422)
            self.assertEqual(reply, {"detail": "weekly_date_measure:G9"})
        prior = self.samples["loss.xlsx"]
        scope = post("inspect", prior)
        choices = dict(JANUARY, confirmed=True, ticket=scope["ticket"], until=scope["until"])
        original = post("check", prior, choices)
        proof = dict(choices, receipt=original["receipt"])
        evidence = post("evidence", prior, proof)
        opts = dict(proof, nextConfirmed=True, nextFormat="xlsx", split=len(prior),
                    nextAsOf="2026-01-26T00:00")
        missing = post("followup", prior + self.samples["gap-g5.xlsx"], opts)
        self.assertIsNone(missing["items"][0]["current"]["contribution"])
        self.assertEqual(missing["nextGaps"][0]["row"], 5)
        issue = post("followup", prior + self.samples["date-g5.xlsx"], opts, 422)
        self.assertEqual(issue, {"detail": "weekly_date_measure:G5"})
        fixed = post("followup", prior + self.samples["fixed-g5.xlsx"], opts)
        self.assertEqual(fixed["items"][0]["current"]["contribution"], "623.00")
        self.assertNotEqual(fixed["followupReceipt"], missing["followupReceipt"])
        self.assertEqual(post("followup", prior + self.samples["gap-g5.xlsx"], opts), missing)
        self.assertEqual(post("evidence", prior, proof), evidence)

    def test_practice_to_third_week_is_limited_to_generated_files(self):
        prior, follow = self.samples["practice.csv"], self.samples["next.csv"]
        for name in ("practice.csv", "next.csv"):
            self.assertEqual(self.call("/"+name), (200, self.samples[name]))
        for name in ("practice.css", "practice.js", "weekly-review.js"):
            self.assertEqual(self.call("/"+name)[0], 200)

        status, raw = self.call("/weekly/csv/inspect", prior)
        self.assertEqual(status, 200)
        scope = json.loads(raw)
        choices = dict(ticket=scope["ticket"], until=scope["until"], confirmed=True,
                       basis="gross", zone="Asia/Shanghai", asOf="2026-03-09T10:00")
        status, raw = self.call("/weekly/csv/check", prior, choices)
        self.assertEqual(status, 200)
        result = json.loads(raw)
        self.assertEqual([(f["kind"], f["impact"]) for f in result["findings"]],
                         [("opportunity", "140.00"), ("risk", "350.50")])
        opts = dict(choices, receipt=result["receipt"], nextFormat="csv", split=len(prior),
                    nextConfirmed=True, nextAsOf="2026-03-16T10:00")
        path = "/weekly/csv/followup"
        for body in (prior + follow[:-1], prior[1:] + follow, prior + b"unrecognised", follow + prior):
            self.assertEqual(self.call(path, body, opts)[0], 403)
        status, raw = self.call(path, prior + follow, opts)
        self.assertEqual(status, 200)
        replay = json.loads(raw)
        self.assertEqual(replay["nextRows"], 42)
        item = next(item for item in replay["items"] if item["product"] == "dev-005")
        self.assertEqual((item["baseline"]["contribution"], item["current"]["contribution"]),
                         ("-350.50", "280.00"))
