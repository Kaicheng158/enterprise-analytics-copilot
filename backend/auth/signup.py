"""One mailbox proof per new account. Never promote a preview proof to live delivery."""
from email import policy
from email.parser import BytesParser
from functools import partial
import hmac
import re
import secrets
import time
from typing import Literal
from uuid import uuid4

import psycopg
from pydantic import Field, field_validator

from backend.tools.models import StrictModel
from .models import AuthServiceError, RegisterRequest, normalize_account

EXPIRY, COOLDOWN, LOCKOUT, MAX_FAILURES = 600, 60, 900, 5


class CodeRequest(StrictModel):
    account: str = Field(min_length=3, max_length=254)
    lang: Literal["zh", "en"]

    @field_validator("account")
    @classmethod
    def normalized(cls, value):
        return normalize_account(value)


class VerifiedSignup(RegisterRequest):
    verification_id: str = Field(pattern="^[0-9a-f]{32}$", repr=False)
    verification_code: str = Field(pattern="^[0-9]{6}$", repr=False)


def provision(conn):
    # Only local rehearsals. No address, code, password, or provider secret in either table.
    conn.execute("""CREATE TABLE product_auth.signup_challenges (
        target text PRIMARY KEY, challenge text NOT NULL, proof text NOT NULL,
        issued bigint NOT NULL, failures smallint NOT NULL, blocked_until bigint NOT NULL)""")
    conn.execute("""CREATE TABLE product_auth.mailbox_proofs (
        user_id uuid PRIMARY KEY REFERENCES product_auth.users(user_id) ON DELETE CASCADE,
        channel text NOT NULL CHECK(channel IN ('local','brevo')), proof text NOT NULL)""")
    conn.execute("REVOKE ALL ON product_auth.signup_challenges, product_auth.mailbox_proofs FROM PUBLIC")


def _fail(reason):
    raise AuthServiceError("auth_verification_" + reason)


class Registration:
    def __init__(self, profile, provider=None, *, owner_delivery=False):
        from backend.local_tables.weekly_store import disposable, rehearsal
        from backend.local_tables.brevo_delivery import BrevoConfig
        from backend.product_facade.studio_profile import PRACTICE_HOME, PRACTICE_PORT, HOST
        if owner_delivery:
            if (owner_delivery is not True or type(provider) is not BrevoConfig
                    or profile.root != PRACTICE_HOME or profile.origin != f"http://{HOST}:{PRACTICE_PORT}"):
                raise ValueError("Expected dedicated owner delivery profile")
        elif not rehearsal(profile.root) or (provider is not None and not disposable(profile.root)):
            raise ValueError("Practice registration requires a local inbox")
        self.owner_delivery = owner_delivery
        self.profile = profile
        self.provider = provider
        self.channel = "local" if provider is None else "brevo"

    def _sign(self, *parts):
        from backend.local_tables.weekly_routes import sign
        return sign(self.profile, "registration-v1", self.channel, *parts)

    def _target(self, account):
        if self.provider is not None and not self.provider.allows(account):
            _fail("restricted")
        return self._sign("target", account)

    def _reserve(self, conn, target):
        challenge = uuid4().hex
        code = f"{secrets.randbelow(1000000):06}"
        proof = self._sign("challenge", target, challenge, code)
        now = int(time.time())
        conn.execute("""DELETE FROM product_auth.signup_challenges
                        WHERE issued<=%s AND blocked_until<=%s""", (now-EXPIRY, now))
        row = conn.execute("""
            INSERT INTO product_auth.signup_challenges AS c
                (target,challenge,proof,issued,failures,blocked_until) VALUES (%s,%s,%s,%s,0,0)
            ON CONFLICT (target) DO UPDATE SET challenge=excluded.challenge, proof=excluded.proof,
                issued=excluded.issued, failures=0, blocked_until=0
            WHERE c.issued<=%s AND c.blocked_until<=%s RETURNING 1
            """, (target, challenge, proof, now, now-COOLDOWN, now)).fetchone()
        if not row:
            _fail("limited")
        return challenge, code

    def issue(self, body):
        """Reserve before I/O. Even an ambiguous send consumes the cooldown."""
        from backend.local_tables import weekly_mail_render, weekly_smtp
        account = body.account
        target = self._target(account)
        try:
            with self.profile.connections() as conn, conn.transaction():
                challenge, code = self._reserve(conn, target)
            content = weekly_mail_render.render("register", lang=body.lang, code=code)
            result = {"verification_id": challenge}
            if self.provider is None:
                raw = weekly_smtp.send("studio-" + target[:16] + "@example.invalid", challenge, *content)
                msg = BytesParser(policy=policy.default).parsebytes(raw)
                codes = re.findall(r"(?m)^([0-9]{6})\r?$", msg.get_body(preferencelist=("plain",)).get_content())
                if codes != [code]:
                    _fail("unavailable")
                result["preview_code"] = codes[0]
            else:
                from backend.local_tables import brevo_delivery
                brevo_delivery.send(self.provider, account, challenge, *content)
            return result
        except (psycopg.Error, OSError, weekly_smtp.DeliveryError):
            _fail("unavailable")

    def _consume(self, conn, target, challenge, code):
        row = conn.execute("""
            SELECT challenge,proof,issued,failures,blocked_until
            FROM product_auth.signup_challenges WHERE target=%s FOR UPDATE""", (target,)).fetchone()
        now = int(time.time())
        if not row or row[0] != challenge:
            _fail("invalid")
        if row[4] > now:
            _fail("limited")
        if row[2] + EXPIRY <= now or not row[1]:
            _fail("invalid")
        if hmac.compare_digest(row[1], self._sign("challenge", target, row[0], code)):
            # Keep the cooldown even after consumption.
            conn.execute("UPDATE product_auth.signup_challenges SET proof='' WHERE target=%s", (target,))
            return None
        blocked = row[3] + 1 >= MAX_FAILURES
        conn.execute("""UPDATE product_auth.signup_challenges
            SET failures=failures+1, blocked_until=%s WHERE target=%s""",
                     (now + LOCKOUT if blocked else 0, target))
        return "limited" if blocked else "invalid"

    def verify(self, request):
        """Spend once under row lock before hashing the password. Failed attempts must commit."""
        target = self._target(request.account)
        reason = "invalid"
        try:
            with self.profile.connections() as conn, conn.transaction():
                reason = self._consume(conn, target, request.verification_id, request.verification_code)
                if not reason:
                    return partial(self._bind, target)
        except (psycopg.Error, OSError):
            _fail("unavailable")
        _fail(reason)

    def _bind(self, target, conn, uid, account):
        if target != self._target(account):
            _fail("invalid")
        # Same transaction as the user, password hash and registration audit event.
        proof = self._sign("verified", str(uid), account)
        conn.execute("INSERT INTO product_auth.mailbox_proofs VALUES (%s,%s,%s)", (uid, self.channel, proof))

    def recipient(self, conn, uid):
        """Re-resolve from the active account on every read and every delivery attempt."""
        row = conn.execute("""
            SELECT u.account_normalized,p.proof FROM product_auth.users u
            JOIN product_auth.mailbox_proofs p USING(user_id)
            WHERE u.user_id=%s AND u.state='active' AND p.channel=%s FOR SHARE OF u,p""",
                           (uid, self.channel)).fetchone()
        # An explicitly reverified preview address is bound to both the unchanged
        # login and the exact configured mailbox. Neither an alias nor a config
        # change is proof of possession.
        if row and self.provider is not None and hmac.compare_digest(
                row[1], self._sign("notification-v1", str(uid), row[0], self.provider.owner)):
            return self.provider.owner, row[1]
        if (row and hmac.compare_digest(row[1], self._sign("verified", str(uid), row[0]))
                and (self.provider is None or self.provider.allows(row[0]))):
            return row[0], row[1]
        return None

    def route(self, conn, uid):
        # Existing rehearsal accounts keep local delivery. Never promote a
        # previous registration proof or default to local for a broken live proof.
        if self.owner_delivery:
            row = conn.execute("SELECT channel FROM product_auth.mailbox_proofs WHERE user_id=%s FOR SHARE",
                               (uid,)).fetchone()
            if row == ("local",):
                return Registration(self.profile)
        return self
