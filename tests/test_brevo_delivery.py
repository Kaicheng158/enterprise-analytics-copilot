"""Brevo wire contract and credential controls. No network, account, or real key."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from backend.local_tables import brevo_delivery as brevo
from scripts import configure_brevo as setup

SENDER = "sender@example.org"
OWNER = "owner+studio@example.org"
KEY = "synthetic-only-" + "x" * 32
MESSAGE_ID = "0" * 32
CONTENT = ("周报", "本周检查已完成。", "<p>本周检查已完成。</p>")


class BrevoDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.config = brevo.BrevoConfig(SENDER, OWNER, KEY)
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(brevo, "CONFIG", temp / "private" / "brevo.json"))
        setup._save(self.config)
        self.connect = self.enterContext(patch.object(brevo.http.client, "HTTPSConnection"))
        self.client = self.connect.return_value
        self.reply = self.client.getresponse.return_value
        self.reply.status = 201
        self.reply.read.return_value = b'{"messageId":"<accepted@example.org>"}'
        self.reply.getheader.return_value = "0"

    def send(self):
        return brevo.send(self.config, OWNER, MESSAGE_ID, *CONTENT)

    def error(self, code):
        with self.assertRaises(brevo.DeliveryError) as failure:
            self.send()
        self.assertEqual(failure.exception.code, code)
        self.assertIsNone(failure.exception.__context__)
        self.assertNotIn(KEY, str(failure.exception))

    def test_verified_tls_one_recipient_stable_id_for_retry(self):
        for _ in range(2):
            self.assertIsNone(self.send())
            args, kwargs = self.connect.call_args
            self.assertEqual(args, ("api.brevo.com",))
            self.assertTrue(kwargs["context"].check_hostname)
            self.assertEqual(kwargs["context"].verify_mode, ssl.CERT_REQUIRED)
            self.assertGreater(kwargs["timeout"], 0)
            args, kwargs = self.client.request.call_args
            self.assertEqual(args, ("POST", "/v3/smtp/email"))
            self.assertEqual(kwargs["headers"]["api-key"], KEY)
            self.assertNotIn(KEY.encode(), kwargs["body"])
            self.assertEqual(json.loads(kwargs["body"]), {
                "sender": {"name": "Analytics Copilot", "email": SENDER},
                "to": [{"email": OWNER}], "subject": CONTENT[0],
                "textContent": CONTENT[1], "htmlContent": CONTENT[2],
                "headers": {"idempotencyKey": str(UUID(hex=MESSAGE_ID))},
            })
            self.reply.read.assert_called_with(brevo.MAX_REPLY + 1)
        self.assertEqual(self.client.request.call_count, 2)
        self.assertEqual(self.client.close.call_count, 2)

    def test_no_override_or_malformed_payload_reaches_wire(self):
        for index, value in ((0, None), (1, "someone@example.org"), (1, OWNER + "\r\nTo: a@example.org"),
                             (1, OWNER.upper()), (2, "bad"), (3, "Report\nBCC: a@example.org"),
                             (4, "\ud800"), (5, "报" * brevo.MAX_BYTES)):
            args = [self.config, OWNER, MESSAGE_ID, *CONTENT]
            args[index] = value
            with self.subTest(index=index), self.assertRaises(brevo.DeliveryError) as failure:
                brevo.send(*args)
            self.assertEqual(failure.exception.code, "permanent")
        self.connect.assert_not_called()

    def test_running_worker_stops_on_revocation_or_key_rotation(self):
        setup._save(brevo.BrevoConfig(SENDER, OWNER, KEY + "2"), replace=True)
        ledger = brevo.CONFIG.parent / brevo.BUDGET
        before = ledger.read_bytes()
        self.error("permanent")
        brevo.CONFIG.unlink()
        self.error("permanent")
        self.connect.assert_not_called()
        self.assertEqual(ledger.read_bytes(), before)

    def test_unknown_after_write_never_resends_or_follows_redirect(self):
        for status in (200, 204, 301, 307, 308, 408, 500, 502, 503):
            self.reply.status = status
            self.error("unknown")
        self.assertEqual(self.client.request.call_count, 9)
        self.client.request.side_effect = TimeoutError(KEY)
        self.error("unknown")
        self.client.request.side_effect = None
        self.client.getresponse.side_effect = brevo.http.client.RemoteDisconnected(KEY)
        self.error("unknown")

    def test_bad_or_duplicate_ack_unknown(self):
        for body in (b"{}", b"[]", b"not json", b'{"messageId":""}',
                     b'{"messageId":true}', b" " * brevo.MAX_REPLY + b"{}"):
            self.reply.read.return_value = body
            self.error("unknown")
        self.reply.status = 400
        self.reply.read.return_value = b'{"code":"duplicate_parameter"}'
        self.error("unknown")
        self.reply.read.return_value = b'{"code":"invalid_parameter"}'
        self.error("permanent")

    def test_explicit_refusal_or_failure_before_request(self):
        self.client.connect.side_effect = ssl.SSLCertVerificationError(KEY)
        self.error("permanent")
        self.client.connect.side_effect = ConnectionRefusedError(KEY)
        self.error("retry")
        self.client.request.assert_not_called()
        self.client.connect.side_effect = None
        self.reply.status = 429
        self.error("retry")
        self.reply.getheader.return_value = "3600"
        self.error("permanent")
        for status in (401, 403, 422):
            self.reply.status = status
            self.error("permanent")


class LocalBrevoSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.temp / "private" / "brevo.json"
        self.enterContext(patch.object(brevo, "CONFIG", self.file))
        self.config = brevo.BrevoConfig(SENDER, OWNER, KEY)

    def test_interactive_setup_no_mail_no_key_echo(self):
        output = io.StringIO()
        with patch.object(setup.sys, "argv", ["configure_brevo"]), \
                patch.object(setup.sys.stdin, "isatty", return_value=True), \
                patch.object(setup.sys.stderr, "isatty", return_value=True), \
                patch("builtins.input", side_effect=[SENDER, OWNER]), \
                patch.object(setup, "getpass", return_value=KEY), \
                patch.object(brevo.http.client, "HTTPSConnection") as conn, redirect_stdout(output):
            self.assertEqual(setup.main(), 0)
            conn.assert_not_called()
        self.assertNotIn(KEY, output.getvalue())
        self.assertNotIn(KEY, repr(brevo.load_config()))
        self.assertEqual(brevo.load_config(), self.config)
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.file.parent.stat().st_mode & 0o777, 0o700)

    def test_no_silent_replacement(self):
        setup._save(self.config)
        other = brevo.BrevoConfig(SENDER, OWNER, "changed-" + KEY)
        with self.assertRaises(FileExistsError):
            setup._save(other)
        self.assertEqual(brevo.load_config(), self.config)
        setup._save(other, replace=True)
        self.assertEqual(brevo.load_config(), other)
        self.assertEqual({p.name for p in self.file.parent.iterdir()}, {self.file.name, brevo.BUDGET})

    def test_budget_concurrent_calls_key_rotation_and_rolling_window(self):
        setup._save(self.config)
        ledger = self.file.parent / brevo.BUDGET

        def reserve(_):
            try:
                brevo.reserve_free_send()
                return 1
            except brevo.DeliveryError:
                return 0

        with patch.object(brevo.time, "time_ns", return_value=1_800_000_000_000_000_000) as clock:
            with ThreadPoolExecutor(max_workers=6) as pool:
                self.assertEqual(sum(pool.map(reserve, range(30))), 12)
            self.assertEqual(ledger.stat().st_mode & 0o777, 0o600)
            self.assertEqual(len(ledger.read_bytes().splitlines()), 13)
            self.assertNotIn(OWNER, ledger.read_text())
            setup._save(brevo.BrevoConfig(SENDER, OWNER, KEY + "2"), replace=True)
            clock.return_value += brevo.WINDOW_NS - 1
            self.assertEqual(reserve(None), 0)
            clock.return_value += 1
            self.assertEqual(reserve(None), 1)
            clock.return_value -= 1
            self.assertEqual(reserve(None), 0)

    def test_missing_broken_or_unsafe_budget_prevents_network(self):
        setup._save(self.config)
        ledger = self.file.parent / brevo.BUDGET

        def denied():
            with patch.object(brevo.http.client, "HTTPSConnection") as conn, \
                    self.assertRaises(brevo.DeliveryError) as failure:
                brevo.send(self.config, OWNER, MESSAGE_ID, *CONTENT)
            self.assertEqual(failure.exception.code, "permanent")
            conn.assert_not_called()

        ledger.chmod(0o644)
        denied()
        ledger.chmod(0o600)
        with patch.object(os, "fsync", side_effect=OSError()):
            denied()
        ledger.write_bytes(ledger.read_bytes() + b"1")
        denied()
        ledger.unlink()
        denied()
        self.assertFalse(ledger.exists())
        self.assertRaises(FileNotFoundError, setup._save, self.config, replace=True)

    def test_unsafe_address_and_key_rejected(self):
        for address in ("some@host", "a,b@host.org", "x@host.org\n", "a..a@host.org", "a@-host.org"):
            with self.assertRaises(brevo.BrevoConfigError):
                brevo.BrevoConfig(SENDER, address, KEY)
            with self.assertRaises(brevo.BrevoConfigError):
                brevo.BrevoConfig(address, OWNER, KEY)
        for key in ("", KEY + "\n", KEY + "\r\ncc: user", KEY + " "):
            with self.assertRaises(brevo.BrevoConfigError):
                brevo.BrevoConfig(SENDER, OWNER, key)

    def test_missing_malformed_or_unsafe_files_fail_closed(self):
        self.assertRaises(brevo.BrevoConfigError, brevo.load_config)
        setup._save(self.config)
        self.file.chmod(0o644)
        self.assertRaises(brevo.BrevoConfigError, brevo.load_config)
        self.file.chmod(0o600)
        self.file.parent.chmod(0o755)
        self.assertRaises(brevo.BrevoConfigError, brevo.load_config)
        self.file.parent.chmod(0o700)
        self.file.write_text(KEY)
        with self.assertRaises(brevo.BrevoConfigError) as failure:
            brevo.load_config()
        self.assertIsNone(failure.exception.__context__)
        self.assertNotIn(KEY, str(failure.exception))

    def test_links_rejected(self):
        setup._save(self.config)
        target = self.temp / "other"
        os.link(self.file, target)
        self.assertRaises(brevo.BrevoConfigError, brevo.load_config)
        self.file.unlink()
        self.file.symlink_to(target)
        self.assertRaises(brevo.BrevoConfigError, brevo.load_config)
        folder = self.temp / "other-folder"
        self.file.parent.rename(folder)
        self.file.parent.symlink_to(folder, target_is_directory=True)
        self.assertRaises(brevo.BrevoConfigError, brevo.load_config)
        self.assertRaises(OSError, setup._save, self.config, replace=True)
