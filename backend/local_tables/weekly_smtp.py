"""One-shot SMTP delivery to an isolated Studio mailbox on this machine only.

The receiver has no relay, persistent port, address configuration or credentials.
Only the exact MIME message accepted over the paired connection is returned.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime
import re
import smtplib
import socket

HOST = "127.0.0.1"
HELO = "studio.example.invalid"
SENDER = "reports@example.invalid"
MAX_BYTES = 256 * 1024
TIMEOUT = 2


class DeliveryError(Exception):
    """Only 'retry' may be rescheduled automatically by the outbox."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _message(address, message_id, subject, plain, html):
    if (not all(type(v) is str and v.strip() and "\x00" not in v
                for v in (address, message_id, subject, plain, html))
            or not re.fullmatch(r"studio-[0-9a-f]{16}@example\.invalid", address)
            or not re.fullmatch(r"[0-9a-f]{32}", message_id)
            or len(subject) > 180 or re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", subject)
            or len(plain) + len(html) > MAX_BYTES):
        raise DeliveryError("permanent")
    try:
        msg = EmailMessage(policy=policy.SMTP)
        msg["From"] = f"Analytics Copilot <{SENDER}>"
        msg["To"] = address
        msg["Message-ID"] = f"<{message_id}@example.invalid>"
        msg["Date"] = format_datetime(datetime.now(timezone.utc))
        msg["Subject"] = subject
        msg["Auto-Submitted"] = "auto-generated"
        msg.set_content(plain, charset="utf-8", cte="base64")
        msg.add_alternative(html, subtype="html", charset="utf-8", cte="base64")
        raw = msg.as_bytes()
    except (TypeError, ValueError):
        raise DeliveryError("permanent") from None
    if len(raw) > MAX_BYTES:
        raise DeliveryError("permanent")
    return raw


def _receive(peer, address, expected):
    """Accept exactly one envelope and reject any changed or oversized body."""
    with peer.makefile("rb") as wire:
        peer.sendall(b"220 Studio preview\r\n")
        for command, reply in (
            (f"EHLO {HELO}", b"250 Studio preview"),
            (f"MAIL FROM:<{SENDER}>", b"250 OK"),
            (f"RCPT TO:<{address}>", b"250 OK"),
            ("DATA", b"354 End with dot"),
        ):
            if wire.readline(512).upper() != command.upper().encode("ascii") + b"\r\n":
                peer.sendall(b"550 Envelope rejected\r\n")
                return None
            peer.sendall(reply + b"\r\n")
        body = bytearray()
        while len(body) <= len(expected):
            line = wire.readline(1002)
            if not line.endswith(b"\r\n"):
                break
            if line == b".\r\n":
                if body != expected:
                    break
                peer.sendall(b"250 Accepted\r\n")
                with suppress(OSError):
                    if wire.readline(512).upper() == b"QUIT\r\n":
                        peer.sendall(b"221 Bye\r\n")
                return bytes(body)
            body.extend(line[1:] if line.startswith(b"..") else line)
        peer.sendall(b"554 Message rejected\r\n")
        return None


def _expect(reply, wanted, *, final=False):
    code, _ = reply
    if code == wanted:
        return
    if 500 <= code < 600:
        raise DeliveryError("permanent")
    if 400 <= code < 500:
        raise DeliveryError("retry")
    raise DeliveryError("unknown" if final else "retry")


def _transmit(client, address, raw):
    # Supply the connected socket and EHLO name explicitly. No DNS or MX lookup.
    smtp = smtplib.SMTP(local_hostname=HELO, timeout=TIMEOUT)
    smtp.sock = client
    try:
        _expect(smtp.getreply(), 220)
        _expect(smtp.ehlo(), 250)
        _expect(smtp.mail(SENDER), 250)
        _expect(smtp.rcpt(address), 250)
        _expect(smtp.docmd("DATA"), 354)
        # Split DATA at 354 so a lost final acknowledgement never triggers a retry.
        try:
            smtp.send(re.sub(br"(?m)^\.", b"..", raw) + b".\r\n")
            _expect(smtp.getreply(), 250, final=True)
        except OSError:
            raise DeliveryError("unknown") from None
        with suppress(OSError):
            smtp.quit()
    finally:
        smtp.close()


def send(address, message_id, subject, plain, html):
    """Return received RFC 5322 bytes. All delivery failures use coarse codes."""
    raw = _message(address, message_id, subject, plain, html)
    accepted = False
    try:
        with socket.socket() as client, socket.socket() as listener:
            listener.settimeout(TIMEOUT)
            client.settimeout(TIMEOUT)
            listener.bind((HOST, 0))
            listener.listen(1)
            client.connect(listener.getsockname())
            peer, remote = listener.accept()
            listener.close()
            with peer:
                if remote != client.getsockname():
                    raise DeliveryError("retry")
                peer.settimeout(TIMEOUT)
                with ThreadPoolExecutor(max_workers=1) as worker:
                    receipt = worker.submit(_receive, peer, address, raw)
                    _transmit(client, address, raw)
                    accepted = True
                    received = receipt.result(timeout=TIMEOUT)
                    if received != raw:
                        raise DeliveryError("unknown")
                    return received
    except (OSError, RuntimeError):
        raise DeliveryError("unknown" if accepted else "retry") from None
