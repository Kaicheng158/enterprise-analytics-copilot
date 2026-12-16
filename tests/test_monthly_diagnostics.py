"""Negative driver controls. Empty output must not be diagnosed as an upload refusal."""

from io import StringIO
import unittest
from unittest.mock import patch

from scripts.monthly_diagnostics import DriverFailure, duration, read_frame


class MonthlyDiagnosticsTests(unittest.TestCase):
    def test_closed_protocol_categories(self):
        for frame, stage in [
            ("", "driver_eof"),
            ("{bad", "driver_json"),
            ("[]", "driver_type"),
            ('{"failure":"not_ready"}', "not_ready"),
            ('{"failure":"form_hidden"}', "form_hidden"),
            ('{"failure":"private input"}', "driver"),
        ]:
            with self.subTest(stage=stage), self.assertRaises(DriverFailure) as error:
                read_frame(StringIO(frame))
            self.assertEqual(error.exception.stage, stage)
            self.assertNotIn("private", str(error.exception))
        self.assertEqual(read_frame(StringIO('{"check":true}')), {"check": True})

    def test_forward_and_backward_discontinuity(self):
        for delta in (4015, -4015, 0):
            with patch(
                "scripts.monthly_diagnostics.clock", return_value=(10, 10010 + delta)
            ):
                self.assertEqual(
                    duration((2, 10002)), dict(seconds=8, calendar=8 + delta)
                )
