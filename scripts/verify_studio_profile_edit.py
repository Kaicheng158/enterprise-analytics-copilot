"""Test Studio display-name edits on two synthetic accounts in a disposable database."""

from uuid import uuid4

from scripts.verify_tables import LocalSession, isolated, running

PROFILE = "/product-api/v2/profile"


def current(client):
    # A session refresh rotates the token required by the next write.
    view = client.call("/auth-api/session")
    client.csrf = view["csrf_token"]
    return view["user"]


def main():
    if not __debug__:
        raise RuntimeError("Checks must be enabled")
    with isolated() as profile:
        assert profile.origin == LocalSession.origin == "http://127.0.0.1:8836"
        with running(profile):
            owner, peer = [LocalSession(uuid4().hex + "@example.com") for _ in range(2)]
            assert all(c.cookie.startswith(profile.cookie + "=") for c in (owner, peer))
            user, other = current(owner), current(peer)
            assert user["user_id"] != other["user_id"]
            marker = "Private-" + uuid4().hex
            draft = dict(display_name=marker, expected_display_name=user["display_name"])
            private = [marker, user["account"], other["account"], user["user_id"], other["user_id"],
                       owner.csrf, peer.csrf, owner.cookie.split("=", 1)[1], peer.cookie.split("=", 1)[1]]

            def reject(code, body, headers=None):
                error = owner.call(PROFILE, body, headers=headers, expected=(code,))
                assert not any(value in str(error) for value in private)

            reject(401, draft, {"Cookie": ""})
            reject(403, draft, {"X-CSRF-Token": ""})
            reject(403, draft, {"X-CSRF-Token": peer.csrf})
            reject(403, draft, {"Origin": "https://other.example.com"})
            reject(422, dict(draft, user_id=other["user_id"]))
            reject(422, dict(draft, account=other["account"]))
            reject(422, dict(display_name=marker))
            for bad in ("   ", marker * 3, 123, None):
                reject(422, dict(draft, display_name=bad))
            assert current(owner) == user and current(peer) == other

            updated = dict(user, display_name="新名字 Alex")
            response = owner.call(PROFILE, dict(draft, display_name="  新名字  Alex  "))
            assert response == {"display_name": updated["display_name"]}
            private.extend([updated["display_name"], owner.csrf])
            reject(409, draft)
            assert current(owner) == updated and current(peer) == other

        # Ensure a fresh sign-in after restarting the Web process sees the stored name.
        with running(profile):
            owner.cookie = owner.csrf = ""
            login = owner.call("/auth-api/login", dict(account=user["account"], password=owner.login_key))
            assert login["user"] == updated and current(peer) == other
    print("Studio profile edits, isolation, rejected writes, stale name and restart passed")


if __name__ == "__main__":
    main()
