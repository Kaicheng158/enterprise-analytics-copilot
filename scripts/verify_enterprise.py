"""Authenticated synthetic cross-session rehearsal, isolated PG17 only."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from uuid import UUID, uuid4

from backend.local_tables import enterprise_vault as vault, operating
from backend.local_tables.enterprise_policy import Denied
from scripts import studio_preview as preview, verify_studio_sync as sync
from scripts.verify_columnar import verify_pg

PORT = 18857
ORIGIN = f"http://127.0.0.1:{PORT}"


def refused(action):
    try:
        action()
    except Denied:
        return
    raise AssertionError("Unexpected restore")


def recovery(profile, pid, read, expected):
    # Runtime has no backup endpoint. Simulate losing only this disposable document,
    # preserving the authenticated head independently of the restored body.
    assert profile.origin == ORIGIN and sync.PORT == PORT
    assert profile.root.name.startswith("eac-studio-tables-")
    secret = profile.signing.encode()
    with profile.connections() as conn, conn.transaction():
        owner, binding, now = conn.execute("""
            SELECT owner_user_id,binding,floor(extract(epoch FROM clock_timestamp()))::bigint
            FROM product_facade.enterprise_head WHERE project_id=%s FOR UPDATE
        """, (pid,)).fetchone()
        ids = (pid, owner)
        args = (conn, ids, binding, now)
        backup = vault.backup(*args, secret=secret)
        refused(lambda: vault.restore(*args, backup, secret=secret))
        assert conn.execute("DELETE FROM product_facade.enterprise_vault "
                            "WHERE project_id=%s AND owner_user_id=%s", ids).rowcount == 1
    read(expected=(403,))
    with profile.connections() as conn, conn.transaction():
        args = (conn, ids, binding, now)
        refused(lambda: vault.restore(*args, backup[:-1], secret=secret))
        refused(lambda: vault.restore(conn, ids, "0"*64, now, backup, secret=secret))
        refused(lambda: vault.restore(conn, ids, binding, expected["expires"], backup, secret=secret))
        start = perf_counter()
        restored, expires, _ = vault.restore(*args, backup, secret=secret)
        assert (restored, expires) == (expected["version"], expected["expires"])
    assert read() == expected
    print("PASS PG17 restore and authenticated reread (ms)", round((perf_counter()-start)*1000, 2))
    return ids, binding, now, backup


def exercise(profile):
    preview.database(profile)
    print(verify_pg(profile))
    with sync.web(profile, weekly_examples=preview.sample_files()):
        shell = preview.read_http("GET", "/studio/", 200)
        assert b'<meta name="enterprise-demo" content="synthetic">' in shell
        assert b"mountLab" in preview.read_http("GET", "/studio/enterprise.js", 200)
        email = uuid4().hex + "@example.com"
        owner = sync.Browser(email)
        peer = owner.another(email)
        other = sync.Browser(uuid4().hex+"@example.com")
        pid = sync.project(owner, "Synthetic business")
        root = "/product-api/v2/projects/" + pid
        api = root + "/tables/enterprise/"

        def read(**kw):
            return peer.call(api+"read", {}, **kw)

        initial = read()
        assert not initial["active"] and not initial["version"] and not initial["expires"]
        other.call(api+"read", {}, expected=(404,))
        owner.call(api+"read", {"role":"owner"}, expected=(422,))
        owner.call(api+"compare", {"version":"", "rules":{"sql":"no"}}, expected=(422,))
        plan = dict(version="", rules=operating.DEFAULT)
        unit = dict(plan, rules=dict(operating.DEFAULT, cost="unit"))
        blocked = owner.call(api+"compare", unit)
        owner.call(api+"publish", dict(unit, receipt=blocked["receipt"]), expected=(422,))
        checked = owner.call(api+"compare", plan)
        assert read() == initial
        assert checked["report"]["products"][0]["contribution"] == 8000
        payload = dict(plan, receipt=checked["receipt"])
        owner.call(api+"publish", dict(payload, receipt="bad"), expected=(409,))
        peer.call(api+"publish", payload, expected=(409,))
        second_payload = dict(plan, receipt=peer.call(api+"compare", plan)["receipt"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            pair = list(pool.map(lambda c, p: c.call(api+"publish", p, expected=(200,409)),
                                 (owner, peer), (payload, second_payload)))
        assert sum(r.get("active")==1 for r in pair) == 1
        first = read()
        assert first["active"] == 1 and first["auditCount"] >= 4
        plan = dict(version=first["version"], rules=dict(operating.DEFAULT, refund="order"))
        check = peer.call(api+"compare", plan)
        assert len(check["changes"]) == 2 and read() == first
        result = peer.call(api+"publish", dict(plan, receipt=check["receipt"]))
        second = read()
        assert result["version"] == second["version"] and result["expires"] == first["expires"]
        assert second["active"] == 2 and second["report"]["products"][0]["contribution"] == -2000
        assert second["history"][0]["report"] == first["report"]
        assert second["history"][0]["state"] == "archived"
        other.call(api+"publish", payload, expected=(404,))
        print("PASS approved changes, two writers, rejected overrides, immutable history and account boundaries")
        ids, binding, now, blob = recovery(profile, UUID(pid), read, second)
        revoked = peer.call(api+"revoke", dict(version=second["version"]))
        assert revoked["active"] == 0 and revoked["history"][-1]["state"] == "revoked"
        assert owner.call(api+"clear", dict(version=revoked["version"])) == initial
        with profile.connections() as conn, conn.transaction():
            refused(lambda: vault.restore(conn, ids, binding, now, blob, secret=profile.signing.encode()))
        assert read() == initial
        owner.call(api+"publish", payload, expected=(409,))
        plan = dict(version="", rules=operating.DEFAULT)
        checked = owner.call(api+"compare", plan)
        owner.call(api+"publish", dict(plan, receipt=checked["receipt"]))
        current, = owner.projects()
        owner.call(root+"/rename", dict(expected_version=current["project_version"], name="New scope"))
        assert read() == initial
        print("PASS revocation, deletion, stale backup rejection and project changes")
        for client in (other, peer, owner):
            preview.logout(client)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    try:
        preview.probe.check()
        with patch.multiple(sync, PORT=PORT, ORIGIN=ORIGIN), patch.multiple(sync.Browser, port=PORT, origin=ORIGIN):
            sync.state.free(PORT)
            with sync.disposable() as profile:
                exercise(profile)
    except Exception as exc:
        frame = exc.__traceback__
        while frame:
            print(type(exc).__name__, Path(frame.tb_frame.f_code.co_filename).name, frame.tb_lineno)
            frame = frame.tb_next
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
