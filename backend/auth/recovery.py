"""Offline recovery. A published session alone never proves possession of the password."""

from datetime import timedelta
import hmac
import secrets
from typing import Literal

from pydantic import Field, SecretStr, field_validator

from backend.tools.models import StrictModel
from .models import AuthServiceError, normalize_account


class ManageCode(StrictModel):
    action: Literal["issue", "revoke"]
    current_password: SecretStr = Field(min_length=1, max_length=128)


class Recover(StrictModel):
    account: str = Field(min_length=3, max_length=254)
    code: SecretStr = Field(min_length=1, max_length=128)
    new_password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("account")
    @classmethod
    def email(cls, value):
        return normalize_account(value)


def enable_schema(connection):
    from pathlib import Path

    connection.execute(Path(__file__).with_name("recovery.sql").read_text(encoding="utf8"))


class SavedCodes:
    def __init__(self, store, settings, passwords, clock):
        self.store, self.settings = store, settings
        self.passwords, self.clock = passwords, clock
        self.key = settings.rate_limit_secret.get_secret_value().encode()

    def digest(self, kind, subject):
        return hmac.digest(self.key, (kind + "\0" + subject).encode(), "sha256").hex()

    def reserve(self, action, account):
        # Debit before checking proofs, including for nonexistent accounts. Commit independently.
        if not self.settings.enabled or not self.settings.offline_recovery:
            raise AuthServiceError("auth_disabled")
        window = timedelta(seconds=self.settings.failed_login_window_seconds)
        for bucket, subject, limit in (
            ("instance", "", 30),
            (action, account, self.settings.failed_login_limit),
        ):
            key = self.digest("recovery-limit-" + bucket, subject)
            with self.store.recovery_transaction() as conn:
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (int(key[:15], 16),))
                now = self.clock()
                row = conn.execute(
                    """SELECT failure_count,window_started_at FROM product_auth.login_rate_limits
                       WHERE subject_hash=%s FOR UPDATE""",
                    (key,),
                ).fetchone()
                count, start = row if row and now < row[1] + window else (0, now)
                if count >= limit:
                    raise AuthServiceError("auth_rate_limited")
                conn.execute(
                    """INSERT INTO product_auth.login_rate_limits
                       (subject_hash,failure_count,window_started_at,updated_at) VALUES (%s,%s,%s,%s)
                       ON CONFLICT (subject_hash) DO UPDATE SET failure_count=EXCLUDED.failure_count,
                       window_started_at=EXCLUDED.window_started_at,updated_at=EXCLUDED.updated_at""",
                    (key, count + 1, start, max(now, start)),
                )

    def replace(self, conn, uid, account, now):
        code = secrets.token_urlsafe(24)
        until = now + timedelta(days=30)
        conn.execute(
            """INSERT INTO product_auth.saved_codes_v1(user_id,digest,issued_at,expires_at)
               VALUES (%s,%s,%s,%s)
               ON CONFLICT(user_id) DO UPDATE SET digest=EXCLUDED.digest,
               issued_at=EXCLUDED.issued_at,expires_at=EXCLUDED.expires_at""",
            (uid, self.digest("saved-code", account + "\0" + code), now, until),
        )
        return {"code": code, "expires_at": until}

    def manage(self, principal, csrf, body):
        account, uid = principal.account, principal.user_id
        self.reserve("manage", account)
        with self.store.recovery_transaction() as conn:
            row = conn.execute(
                """SELECT c.password_hash FROM product_auth.credentials c
                   JOIN product_auth.users u USING(user_id) WHERE c.user_id=%s AND u.state='active'
                   FOR UPDATE OF c,u""",
                (uid,),
            ).fetchone()
            if not row or not self.passwords.verify(row[0], body.current_password.get_secret_value()):
                raise AuthServiceError("auth_invalid_credentials")
            session = conn.execute(
                """SELECT csrf_token_hash,expires_at FROM product_auth.sessions
                   WHERE session_id=%s AND user_id=%s AND state='active' FOR UPDATE""",
                (principal.session_id, uid),
            ).fetchone()
            conn.execute(
                "SELECT user_id FROM product_auth.saved_codes_v1 WHERE user_id=%s FOR UPDATE", (uid,)
            )
            now = self.clock()
            if not session or session[1] <= now or not self.store.verify_csrf_hash(session[0], csrf):
                raise AuthServiceError("auth_required")
            if body.action == "revoke":
                conn.execute("DELETE FROM product_auth.saved_codes_v1 WHERE user_id=%s", (uid,))
                return {"revoked": True}
            return self.replace(conn, uid, account, now)

    def reset(self, body):
        self.reserve("reset", body.account)
        digest = self.digest("saved-code", body.account + "\0" + body.code.get_secret_value().strip())
        invalid = AuthServiceError("auth_recovery_invalid")
        with self.store.recovery_transaction() as conn:
            # Resolve only by opaque digest. A wrong code never looks up an email address.
            match = conn.execute(
                "SELECT user_id FROM product_auth.saved_codes_v1 WHERE digest=%s", (digest,)
            ).fetchone()
            if not match:
                raise invalid
            uid = match[0]
            cred = conn.execute(
                """SELECT c.password_hash FROM product_auth.credentials c JOIN product_auth.users u USING(user_id)
                   WHERE c.user_id=%s AND u.account_normalized=%s AND u.state='active' FOR UPDATE OF c,u""",
                (uid, body.account),
            ).fetchone()
            code = conn.execute(
                """SELECT issued_at,expires_at FROM product_auth.saved_codes_v1
                   WHERE user_id=%s AND digest=%s FOR UPDATE""",
                (uid, digest),
            ).fetchone()
            if not cred or not code or not code[0] <= self.clock() < code[1]:
                raise invalid
            value = body.new_password.get_secret_value()
            if self.passwords.verify(cred[0], value):
                raise AuthServiceError("auth_recovery_reuse")
            encoded = self.passwords.hash(value)
            # Session issuance locks the same credential before inserting any session.
            conn.execute(
                """SELECT session_id FROM product_auth.sessions
                            WHERE user_id=%s AND state='active' FOR UPDATE""",
                (uid,),
            )
            now = self.clock()
            if not code[0] <= now < code[1]:
                raise invalid
            conn.execute(
                """UPDATE product_auth.credentials SET password_hash=%s,
                         password_policy_version=%s,password_changed_at=%s WHERE user_id=%s""",
                (encoded, self.passwords.algorithm_version, now, uid),
            )
            conn.execute(
                """UPDATE product_auth.sessions SET state='revoked',revoked_at=%s
                            WHERE user_id=%s AND state='active'""",
                (now, uid),
            )
            return self.replace(conn, uid, body.account, now)
