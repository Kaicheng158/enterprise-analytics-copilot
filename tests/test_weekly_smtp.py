"""Disposable SMTP checks. Never address a real mailbox or leave loopback."""

from concurrent.futures import ThreadPoolExecutor
from email import policy
from email.parser import BytesParser
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import weekly_smtp as mail

ADDRESS = "studio-1234567890abcdef@example.invalid"
MESSAGE = "abcdef01" * 4
SUBJECT = "经营周报 · Weekly check"
PLAIN = "测试周报\n.\n..First\n贡献额 861.00 AUD"
HTML = "<h1>经营周报</h1><p>贡献额 861.00 AUD</p>"
ARGS = (ADDRESS, MESSAGE, SUBJECT, PLAIN, HTML)


class PreviewSMTPTests(TestCase):
    def denied(self, code, *args):
        with self.assertRaises(mail.DeliveryError) as err:
            mail.send(*args)
        self.assertEqual(err.exception.code, code)
        self.assertEqual(str(err.exception), code)

    def test_receives_multipart_over_paired_loopback_connection(self):
        receiver = mail._receive
        captures = []

        def record(peer, recipient, expected):
            self.assertEqual(peer.getsockname()[0], "127.0.0.1")
            self.assertEqual(peer.getpeername()[0], "127.0.0.1")
            self.assertEqual(recipient, ADDRESS)
            received = receiver(peer, recipient, expected)
            captures.append(received)
            return received

        with patch.object(mail, "_receive", record), \
                patch.object(mail.socket, "getfqdn", side_effect=AssertionError("DNS")), \
                patch.object(mail.socket, "getaddrinfo", side_effect=AssertionError("DNS")):
            raw = mail.send(*ARGS)
        self.assertEqual(captures, [raw])
        self.assertTrue(raw.endswith(b"\r\n"))
        self.assertNotRegex(raw, br"(?<!\r)\n|\r(?!\n)")
        self.assertLessEqual(max(map(len, raw.split(b"\r\n"))), 998)
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        self.assertEqual(msg["To"], ADDRESS)
        self.assertEqual(msg["From"].addresses[0].addr_spec, "reports@example.invalid")
        self.assertEqual(msg["Subject"], SUBJECT)
        self.assertEqual(msg["Message-ID"], f"<{MESSAGE}@example.invalid>")
        self.assertIsNotNone(msg["Date"].datetime.tzinfo)
        self.assertNotIn("Bcc", msg)
        self.assertEqual(msg.get_content_type(), "multipart/alternative")
        text, rich = msg.iter_parts()
        for part, kind, value in ((text, "plain", PLAIN), (rich, "html", HTML)):
            self.assertEqual(part.get_content_type(), "text/" + kind)
            self.assertEqual(part.get_content_charset(), "utf-8")
            self.assertEqual(part.get_content().replace("\r\n", "\n").rstrip(), value)

    def test_only_exact_synthetic_mailboxes_and_message_ids_before_opening_socket(self):
        with patch.object(mail.socket, "socket", side_effect=AssertionError("unexpected network")):
            for i, invalid in (
                (0, None), (0, "other@example.invalid"), (0, ADDRESS + "\r\nBcc: x"),
                (0, ADDRESS + "," + ADDRESS), (0, ADDRESS.replace("@example.", "@examplex")),
                (0, ADDRESS.upper()), (0, ADDRESS.replace("invalid", "com")),
                (1, "f" * 31), (1, "g" * 32), (1, MESSAGE + "\n"),
                (2, "x\r\nBcc: y"), (2, "x\u2028y"), (2, "x" * 181), (2, "\ud800"),
                (3, ""), (3, "\x00"), (4, b"binary"), (4, "欢" * 100000),
            ):
                with self.subTest(index=i, size=len(str(invalid))):
                    self.denied("permanent", *ARGS[:i], invalid, *ARGS[i+1:])

    def test_receiver_rejects_a_substituted_envelope_or_body(self):
        receiver = mail._receive
        for mode in ("recipient", "body"):
            def check(peer, recipient, expected):
                if mode == "recipient":
                    recipient = recipient.replace("123", "456")
                else:
                    expected = expected.replace(b"Subject:", b"Tamperd:")
                return receiver(peer, recipient, expected)

            with self.subTest(mode=mode), patch.object(mail, "_receive", check):
                self.denied("permanent", *ARGS)

    def test_temporary_or_permanent_rejection_and_lost_final_confirmation(self):
        # Exercise actual server responses, including a disconnect after the terminator.
        for response, error in (
            (b"451 Retry later", "retry"), (b"554 Rejected", "permanent"),
            (None, "unknown"), (b"??? unexpected", "unknown"),
        ):
            def reject(peer, address, expected):
                with peer.makefile("rb") as wire:
                    peer.sendall(b"220 Demo\r\n")
                    for reply in (b"250 Hello", b"250 OK", b"250 OK", b"354 Send"):
                        wire.readline(512)
                        peer.sendall(reply + b"\r\n")
                    self.assertEqual(wire.read(len(expected) + 3), expected + b".\r\n")
                    if response:
                        peer.sendall(response + b"\r\n")
                    else:
                        peer.shutdown(mail.socket.SHUT_WR)

            with self.subTest(response=response), patch.object(mail, "_receive", reject):
                self.denied(error, *ARGS)

    def test_failure_before_body_transmission_can_retry(self):
        with patch.object(mail.socket, "socket", side_effect=OSError("local failure")):
            self.denied("retry", *ARGS)
        with patch.object(mail.smtplib.SMTP, "rcpt", return_value=(450, b"Busy")):
            self.denied("retry", *ARGS)

    def test_lost_local_receipt_after_acceptance_cannot_retry(self):
        receiver = mail._receive

        def lost(peer, address, expected):
            receiver(peer, address, expected)
            raise OSError("inbox unavailable")

        with patch.object(mail, "_receive", lost):
            self.denied("unknown", *ARGS)

    def test_concurrent_recipients_do_not_share_messages(self):
        def run(number):
            address = f"studio-{number:016x}@example.invalid"
            message = f"{number:032x}"
            raw = mail.send(address, message, SUBJECT, str(number), HTML)
            received = BytesParser(policy=policy.default).parsebytes(raw)
            self.assertEqual(received["To"], address)
            self.assertEqual(received["Message-ID"], f"<{message}@example.invalid>")
            self.assertEqual(received.get_body(("plain",)).get_content().strip(), str(number))

        with ThreadPoolExecutor(max_workers=4) as workers:
            list(workers.map(run, range(8)))
