"""Opt-in Brevo transactional delivery for the owner's isolated Studio.

The browser cannot supply an endpoint, sender, recipient override, or key.
Acceptance by Brevo is not evidence of delivery to the user's mailbox.
"""
from contextlib import contextmanager, suppress
from dataclasses import dataclass
import fcntl
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import stat
import time
from uuid import UUID

from .weekly_smtp import DeliveryError, MAX_BYTES

CONFIG = Path.home() / "Library/Application Support/Enterprise Analytics Copilot/brevo.json"
MAX_CONFIG = 4096
MAX_REPLY = 8192
BUDGET = "brevo-attempts-v1.log"
LIMIT = 12
WINDOW_NS = 86_400 * 1_000_000_000
_HEADER = b"studio-brevo-12-rolling-v1\n"
_MAX_LOG = 1024 * 1024


class BrevoConfigError(ValueError):
    def __init__(self):
        super().__init__("Missing or unsafe Brevo settings. Run python -m scripts.configure_brevo.")


def _mailbox(value):
    if type(value) is not str or len(value) > 254:
        return False
    local, _, domain = value.partition("@")
    return (0 < len(local) <= 64 and "." in domain
            and all(re.fullmatch(r"[a-z0-9_+'%=-]+", part) for part in local.split("."))
            and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in domain.split(".")))


@dataclass(frozen=True, slots=True, repr=False)
class BrevoConfig:
    sender: str
    owner: str
    api_key: str

    def __post_init__(self):
        if (not _mailbox(self.owner) or not _mailbox(self.sender)
                or type(self.api_key) is not str or not re.fullmatch(r"[!-~]{16,512}", self.api_key)):
            raise BrevoConfigError()

    def allows(self, recipient):
        # Match the canonical, server-verified account. No alias expansion.
        return type(recipient) is str and recipient == self.owner


@contextmanager
def config_dir():
    """Use the same pinned, private directory for CLI setup and server reads."""
    fd = os.open(CONFIG.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        meta = os.fstat(fd)
        if meta.st_uid != os.getuid() or stat.S_IMODE(meta.st_mode) != 0o700:
            raise BrevoConfigError()
        yield fd
    finally:
        os.close(fd)


def load_config():
    """Never load a key implicitly on import or fall back to another transport."""
    try:
        with config_dir() as directory:
            fd = os.open(CONFIG.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
            with os.fdopen(fd, "rb") as source:
                meta = os.fstat(fd)
                if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid()
                        or meta.st_nlink != 1 or stat.S_IMODE(meta.st_mode) != 0o600
                        or not 0 < meta.st_size <= MAX_CONFIG):
                    raise BrevoConfigError()
                data = source.read(MAX_CONFIG + 1)
                if len(data) == meta.st_size:
                    return BrevoConfig(**json.loads(data))
    except (OSError, TypeError, ValueError, RecursionError):
        pass
    raise BrevoConfigError()


def provision_budget(directory, *, replace):
    """Only the interactive setup can initialize the ledger. Key rotation preserves it."""
    if not replace:
        try:
            fd = os.open(BUDGET, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb", buffering=0) as ledger:
                if ledger.write(_HEADER) != len(_HEADER):
                    raise BrevoConfigError()
                os.fsync(fd)
                os.fsync(directory)
    with _budget(directory):
        pass


@contextmanager
def _budget(directory):
    flags = os.O_RDWR | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(BUDGET, flags, dir_fd=directory), "r+b", buffering=0) as ledger:
        fcntl.flock(ledger, fcntl.LOCK_EX)
        meta = os.fstat(ledger.fileno())
        if (not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid()
                or meta.st_nlink != 1 or stat.S_IMODE(meta.st_mode) != 0o600
                or not os.path.samestat(meta, os.stat(BUDGET, dir_fd=directory, follow_symlinks=False))):
            raise BrevoConfigError()
        raw = ledger.read(_MAX_LOG + 1)
        if (not raw.startswith(_HEADER) or not raw.endswith(b"\n")
                or len(raw) != meta.st_size or len(raw) > _MAX_LOG):
            raise BrevoConfigError()
        times = []
        for line in raw[len(_HEADER):].split(b"\n")[:-1]:
            if not re.fullmatch(rb"[0-9]{19}", line) or (times and int(line) < times[-1]):
                raise BrevoConfigError()
            times.append(int(line))
        yield ledger, times


def reserve_free_send():
    """Shared across projects and preview restarts. Every attempt costs a slot."""
    try:
        with config_dir() as directory, _budget(directory) as (ledger, times):
            now = time.time_ns()
            if (times and times[-1] > now) or (len(times) >= LIMIT and times[-LIMIT] > now - WINDOW_NS):
                raise DeliveryError("permanent")
            line = f"{now}\n".encode("ascii")
            if (len(line) != 20 or ledger.tell() + len(line) > _MAX_LOG
                    or ledger.write(line) != len(line)):
                raise DeliveryError("permanent")
            os.fsync(ledger.fileno())
            return
    except (OSError, BrevoConfigError):
        pass
    raise DeliveryError("permanent")


def _payload(config, recipient, message_id, subject, plain, html):
    if (type(config) is not BrevoConfig or not config.allows(recipient)
            or not all(type(v) is str and v.strip() and "\x00" not in v
                       for v in (message_id, subject, plain, html))
            or not re.fullmatch(r"[a-f0-9]{32}", message_id)
            or len(subject) > 180 or re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", subject)
            or len(plain) + len(html) > MAX_BYTES):
        raise DeliveryError("permanent")
    try:
        raw = json.dumps({
            "sender": {"name": "Analytics Copilot", "email": config.sender},
            "to": [{"email": recipient}],
            "headers": {"idempotencyKey": str(UUID(hex=message_id))},
            "subject": subject,
            "textContent": plain,
            "htmlContent": html,
        }, ensure_ascii=False).encode("utf-8")
        if len(raw) <= MAX_BYTES:
            return raw
    except UnicodeError:
        pass
    raise DeliveryError("permanent")


def _result(response):
    if response.status == 429:
        # The outbox waits at least 60 seconds. Never retry earlier than requested.
        wait = response.getheader("Retry-After", "0")
        return "retry" if re.fullmatch("[0-9]{1,3}", wait) and int(wait) <= 60 else "permanent"
    if response.status in (401, 402, 403, 404, 405, 413, 415, 422):
        return "permanent"
    if response.status not in (201, 400):
        return "unknown"
    body = response.read(MAX_REPLY + 1)
    if len(body) > MAX_REPLY:
        return "unknown"
    receipt = json.loads(body)
    if not isinstance(receipt, dict):
        return "unknown"
    if response.status == 400:
        return "unknown" if receipt.get("code") == "duplicate_parameter" else "permanent"
    accepted = receipt.get("messageId")
    if not isinstance(accepted, str) or not accepted.strip():
        return "unknown"
    return None


def send(config, recipient, message_id, subject, plain, html):
    """One request, no redirects. Only an explicit refusal or pre-write failure is retryable."""
    raw = _payload(config, recipient, message_id, subject, plain, html)
    # A long-running worker must stop on key rotation or local revocation.
    try:
        current = load_config()
    except BrevoConfigError:
        current = None
    if config != current:
        raise DeliveryError("permanent")
    reserve_free_send()
    client = None
    outcome = "retry"
    try:
        # Do not inherit SSLKEYLOGFILE or http.client's global debug level.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_default_certs()
        client = http.client.HTTPSConnection("api.brevo.com", timeout=5, context=context)
        client.set_debuglevel(0)
        client.connect()
        outcome = "unknown"
        client.request("POST", "/v3/smtp/email", body=raw, headers={
            "Accept": "application/json", "Content-Type": "application/json", "api-key": config.api_key,
        })
        outcome = _result(client.getresponse())
    except ssl.SSLCertVerificationError:
        outcome = "permanent"
    except (OSError, ValueError, RecursionError, http.client.HTTPException):
        pass
    finally:
        if client is not None:
            with suppress(OSError):
                client.close()
    if outcome:
        # Outside the except block so the original error cannot expose secrets.
        raise DeliveryError(outcome)
