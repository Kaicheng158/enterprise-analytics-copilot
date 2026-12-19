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
