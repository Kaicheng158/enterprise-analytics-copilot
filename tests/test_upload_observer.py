"""Closed categories and missing-response handling for U1."""
import json
import unittest
from unittest.mock import patch

from scripts import upload_observer as observer


class UploadObserverTests(unittest.TestCase):
    def test_closed_fields(self):
        for value in ("synthetic_private", ["secret"], None, {}, 400):
            for allowed in (observer.PUBLIC, observer.STAGES, observer.REASONS, observer.PARSE):
                self.assertEqual(observer.closed(value, allowed), "other")
            self.assertEqual(observer.classify(json.dumps({"detail": {"code": value}})), "other")
        for code in ("auth_required", "auth_csrf_invalid", "product_request_invalid",
                     "product_authorization_changed", "product_reconciliation_required"):
            self.assertEqual(observer.classify(json.dumps({"detail": {"code": code}})), code)
        for raw in (b"not json", b"{}", b"[]", b"\xff"):
            self.assertEqual(observer.classify(raw), "unclassified")

    def test_no_response_no_status_no_retry(self):
        from scripts import verify_regions
        row = {}
        original = verify_regions.HTTPConnection
        with patch.object(original, "request") as send, \
                patch.object(original, "getresponse", side_effect=TimeoutError("synthetic_private")):
            with self.assertRaises(TimeoutError), observer.upload(row, 2):
                connection = verify_regions.HTTPConnection("127.0.0.1", 8836)
                connection.request("POST", "/")
                connection.getresponse()
            send.assert_called_once()
        self.assertIs(verify_regions.HTTPConnection, original)
        self.assertNotIn("synthetic_private", json.dumps(row))
        event, = row["uploads"]
        self.assertIsNone(event["status"])
        self.assertEqual(event["result"], "response")
        self.assertEqual(event["parses"], [])

    def test_spawn_reentry_excludes_web_and_database_drivers(self):
        import subprocess
        import sys

        subprocess.run([sys.executable, "-B", "-c", """
import runpy
import sys
runpy.run_module("scripts.verify_reliability", run_name="__mp_main__")
import backend.datasets.service
unexpected = {"fastapi", "psycopg", "uvicorn", "scripts.verify_regions",
              "scripts.studio_restart_checks", "scripts.wake_observer"} & sys.modules.keys()
if unexpected:
    raise SystemExit(",".join(sorted(unexpected)))
"""], check=True)
