"""Only a disposable 8836 profile. Never accepts an existing database or directory."""

from unittest.mock import patch
import secrets
from uuid import uuid4
from scripts.studio_recovery import change
from scripts.studio_restart_checks import fresh, Web, Session, Fixtures, project, data, counts, state


def verify():
    state.require(__debug__)
    state.free(8836)
    # Provision the prior schema by omitting only the new extension.
    with patch("backend.auth.recovery.enable_schema", lambda conn: None), fresh() as profile:
        web = Web(profile.root)
        try:
            web.start()
            owner = Session(Fixtures)
            call = owner.call
            config = "/auth-api/config"
            assert call(config)["recovery"] == "hold"
            pid = project(owner, "Private")
            revision = owner.upload(pid, data["sample"](0), "csv").split("/")[-2]
            base = f"/product-api/v2/projects/{pid}/studio"
            turn = str(uuid4())
            call(base, dict(id=turn, revision=revision, question="Sales trend"))
            item = base + "/" + turn
            before = call(item)
            try:
                change(profile, enable=True)
            except (BlockingIOError, OSError, ValueError):
                pass
            else:
                raise AssertionError("live upgrade allowed")
            web.stop()
            change(profile, enable=True)
            web.start()
            assert call(config)["recovery"] == "saved-code-v1"
            assert call(item) == before
            current = Fixtures.registration("owner@example.com")
            code = call(
                "/auth-api/recovery/manage", dict(action="issue", current_password=current["password"])
            )["code"]
            web.stop()
            state.docker("stop", profile.container)
            state.docker("start", profile.container)
            state.wait_database(profile)
            web.start()
            new = secrets.token_urlsafe(24)
            result = call(
                "/auth-api/recovery/reset", dict(account=current["account"], code=code, new_password=new)
            )
            call(item, expected=(401,))
            owner.cookie = owner.csrf = ""
            login = dict(account=current["account"], password=new)
            owner.csrf = call("/auth-api/login", login)["csrf_token"]
            assert call(item) == before
            web.stop()
            change(profile, enable=False)
            web.start()
            assert call(config)["recovery"] == "hold" and call(item) == before
            web.stop()
            change(profile, enable=True)
            web.start()
            call(
                "/auth-api/recovery/reset",
                dict(
                    account=current["account"],
                    code=result["code"],
                    new_password=secrets.token_urlsafe(24),
                ),
                expected=(400,),
            )
            assert call(item) == before
            counts(profile, 1)
            print(
                "Old identity, live refusal, enable, restart, reset, history, suspend and stale-code rejection OK"
            )
        finally:
            web.stop()


if __name__ == "__main__":
    verify()
