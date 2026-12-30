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


def check_preferences(owner, peer, other, root):
    api = root + "/tables/operating-settings/"
    empty = owner.call(api+"load", {})
    assert empty["rules"] is None and empty["expires"] == 0 and empty["version"]
    rules = dict(basis="gross", currency="AUD", age=60, cycle=30, zone="UTC")
    body = dict(confirmed=True, version=empty["version"], rules=rules)
    owner.call(api+"save", body, expected=(403,), headers={"X-CSRF-Token":""})
    owner.call(api+"save", dict(body, confirmed=False), expected=(422,))
    owner.call(api+"save", dict(body, rules=dict(rules, source="private")), expected=(422,))
    other.call(api+"load", {}, expected=(404,))
    with ThreadPoolExecutor(max_workers=2) as pool:
        revisions = list(pool.map(lambda c, age: c.call(
            api+"save", dict(body, rules=dict(rules, age=age)), expected=(200,409)),
            (owner, peer), (60, 90)))
    saved = peer.call(api+"load", {})
    assert saved["rules"] in (rules, dict(rules, age=90))
    assert saved["expires"] > 0 and saved["version"] != empty["version"]
    assert revisions.count(saved) == revisions.count({"detail":"operating_changed"}) == 1
    clear = dict(confirmed=True, version=saved["version"])
    other.call(api+"clear", clear, expected=(404,))
    peer.call(api+"clear", dict(clear, confirmed=False), expected=(422,))
    assert owner.call(api+"load", {}) == saved
    cleared = peer.call(api+"clear", clear)
    assert cleared["rules"] is None and cleared["expires"] == 0
    assert owner.call(api+"load", {}) == cleared
    owner.call(api+"save", body, expected=(409,))
    current = owner.call(api+"save", dict(body, version=cleared["version"]))
    print("PASS PG17 project preferences, concurrent sessions, stale edit, deletion, owner and CSRF")
    return current


def check_upload(owner, peer, other, root):
    from backend.local_tables.clean_export import EXPORT_TYPES
    source = owner.download("/studio/operating-trial.xlsx", EXPORT_TYPES["xlsx"])
    path = root + "/tables/" + str(uuid4())
    owner.call(path+"/upload/xlsx?prepare=true", source, headers={"Content-Type":"application/octet-stream"})
    sync.ready(owner,path,"choose")
    inspect = path+"/operating/inspect"
    run = path+"/operating/check"
    other.call(inspect,{},expected=(404,))
    owner.call(inspect,{},expected=(403,),headers={"X-CSRF-Token":""})
    info = owner.call(inspect,{})
    chosen = {o["kind"]:dict(sheet=o["sheet"],mapping={k:v[0] for k,v in o["columns"].items()})
              for o in info["options"] if not o["missing"]}
    assert len(chosen)==4
    choices = dict(through="2026-01-18",currency="AUD",basis="gross",age=60,cycle=30,confirmed=True,chosen=chosen)
    body = dict(ticket=info["ticket"],choices=choices)
    peer.call(run,body,expected=(409,))
    other.call(run,body,expected=(404,))
    owner.call(run,dict(body,choices=dict(choices,confirmed=False)),expected=(422,))
    response = owner.call(run,body)
    assert response["report"]["total"]==4
    assert response["report"]["findings"]==[["loss","B",21000,"2026-01-12"],["stale","C · L1",32000,95],["overdue","I1",25000,21]]
    assert response["evidence"]["products"]["rows"][-1][0]==29
    assert "Pricing" not in str(response["evidence"])
    owner.call(path+"/select", dict(indexes=[0]))
    assert sync.ready(owner,path)["rows"]==28
    assert owner.call(run,body)["report"]==response["report"]
    owner.call(path+"/delete",{})
    owner.call(run,body,expected=(404,))
    print("PASS workbook download, current project, 4 modules, recheck, CSRF, second session and delete")


def check_rolling(owner, peer, other, root, *, repeats=1, month_first=False):
    """Exceed all three legacy limits, through real upload, owner and PG17 checks."""
    from time import sleep
    path = root + "/tables/" + str(uuid4())
    journal = root + "/tables/weekly-journal/"
    count = 4096
    pattern = "1/{}/2026" if month_first else "2026-01-{:02d}"
    source = ("InvoiceDate,StockCode,Quantity,UnitPrice,RecordID\n" + "".join(
        f"{pattern.format(day)},SKU{i},{1 + (day >= 19)},1.25,private-{day}-{i}-{n}\n"
        for day in range(5,26) for i in range(count) for n in range(repeats))).encode()
    assert len(source) > 2*1024**2
    owner.call(path+"/upload/csv", source, headers={"Content-Type":"application/octet-stream"})
    until = perf_counter() + 60*repeats
    # The separate free-analysis reader need not recognize these headers.
    while owner.call(path)["stage"] not in ("ready", "failed", "choose", "review"):
        assert perf_counter() < until
        sleep(.1)
    api = path + "/operating/"
    inspected = owner.call(api+"inspect", {})
    ticket = inspected["ticket"]
    if month_first:
        option = inspected["options"][0]
        assert (option["dateOrder"], option["from"], option["through"]) == ("mdy", "2026-01-05", "2026-01-25")
    choices = dict(through="2026-01-18", currency="AUD", basis="net", age=60, cycle=30,
                   period="recent", confirmed=True, chosen=dict(products=dict(
                       sheet=0, mapping=dict(day=0, sku=1, qty=2, price=3, id=4))))
    request = dict(ticket=ticket, choices=choices, consent=True, version="")
    for invalid in (dict(consent=False), dict(watch=[]), dict(version=None)):
        owner.call(api+"save", dict(request, **invalid), expected=(422,))
    peer.call(api+"save", request, expected=(409,))
    other.call(api+"save", request, expected=(404,))
    owner.call(api+"save", request, expected=(403,), headers={"X-CSRF-Token":""})
    assert peer.call(journal+"load", {})["baseline"] is None
    saved = owner.call(api+"save", request)
    assert peer.call(journal+"load", {}) == saved
    assert saved["baseline"]["weeks"][1]["net"] == count*7*125*repeats
    assert saved["baseline"]["weeks"][0]["items"] == count
    assert saved["baseline"]["metric"] == "net"
    assert not any(k in str(saved) for k in ("private-", "fingerprint", "'ids'", "evidence"))
    owner.call(api+"save", request, expected=(409,))
    updated = dict(request, version=saved["version"], choices=dict(choices,period="single",through="2026-01-25"))
    other.call(api+"next", updated, expected=(404,))
    review = owner.call(api+"next", updated)
    assert review["expires"] == saved["expires"] and review["baseline"] == saved["baseline"]
    assert review["reports"][0]["week"]["net"] == count*7*250*repeats
    assert review["reports"][0]["items"][0]["delta"] == f"{8.75*repeats:.2f}"
    owner.call(api+"next", updated, expected=(409,))
    assert owner.call(api+"next", dict(updated, version=review["version"])) == review
    owner.call(path+"/delete", {})
    owner.call(api+"next", updated, expected=(404,))
    assert peer.call(journal+"load", {}) == review
    assert peer.call(journal+"erase", dict(version=review["version"],confirmed=True))["baseline"] is None
    assert owner.call(journal+"load", {})["version"] == ""
    print(f"PASS rolling PG17, {count*21*repeats} lines, 4096 SKUs, replay, private IDs, stale writer, erase")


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
        saved = check_preferences(owner, peer, other, root)
        check_upload(owner, peer, other, root)
        check_rolling(owner, peer, other, root)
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
        settings = root + "/tables/operating-settings/load"
        assert peer.call(settings, {}) == saved  # file deletion and journal changes are independent
        current, = owner.projects()
        owner.call(root+"/rename", dict(expected_version=current["project_version"], name="New scope"))
        assert read() == initial
        reset = peer.call(settings, {})
        assert reset["rules"] is None and reset["version"] != saved["version"]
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
