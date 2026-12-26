"""Synthetic MON-02 / ACT-03 login and retention checks in a fresh loopback PG17."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import gettempdir
from threading import Barrier
import time
from unittest.mock import patch
from uuid import UUID, uuid4

from scripts import studio_preview as preview
from scripts import verify_studio_sync as sync
from scripts.verify_weekly import CHOICE


EMPTY = dict(version="", expires=0, baseline=None, reports=[], records=[])


def database(profile):
    state = sync.state
    assert state.HOST == "127.0.0.1" and sync.PORT > 20000 and profile.origin == sync.ORIGIN
    assert profile.root.parent == Path(gettempdir()).resolve() and profile.root.name.startswith("eac-studio-tables-")
    assert state.StudioProfile.load(profile.root) == profile and state.check_container(profile) == "running"
    assert state.docker("port", profile.container, "5432/tcp") == f"127.0.0.1:{profile.port}"
    assert state.docker("inspect", "--type=container", "--format", "{{.Config.Image}}",
                        profile.container) == preview.probe.image_pin()
    with profile.connections() as conn:
        assert conn.info.server_version // 10000 == 17
        assert conn.info.user == state.ROLE and conn.info.dbname == profile.database
        applied = conn.execute("SELECT name,sha256 FROM app_migrations.applied ORDER BY name").fetchall()
        assert applied == [(n, d) for n, _, d in state.migration_files(state.ROOT / "migrations")]
        return conn.execute("SELECT pg_postmaster_start_time()").fetchone()[0]


def upload(client, path, data, opts, code=200, **headers):
    return client.call(path, data, expected=(code,), headers={
        "Content-Type": "application/octet-stream", "X-Weekly": json.dumps(opts), **headers})


def save(owner, tables, source):
    path = tables + "/weekly/csv/"
    scope = upload(owner, path + "inspect", source, {})
    opts = dict(CHOICE, ticket=scope["ticket"], until=scope["until"], confirmed=True)
    result = upload(owner, path + "check", source, opts)
    proof = dict(opts, receipt=result["receipt"])
    journal = tables + "/weekly-journal/"
    assert owner.call(journal + "load", {}) == EMPTY
    endpoint = journal + "save/csv"
    upload(owner, endpoint, source, proof, 422)
    consent = {"X-Retain": "summary-28d"}
    upload(owner, endpoint, source.replace(b"dev-005", b"dev-006", 1), proof, 409, **consent)
    assert owner.call(journal + "load", {}) == EMPTY
    before = int(time.time())
    saved = upload(owner, endpoint, source, proof, **consent)
    assert before <= saved["expires"] - 28 * 86400 <= int(time.time())
    assert saved["version"] and saved["reports"] == saved["records"] == []
    items = [{"product": i["product"], "weeks": i["weeks"]} for i in result["items"]]
    assert saved["baseline"]["items"] == items and saved["baseline"]["findings"] == result["findings"]
    assert not {"ids", "source", "receipt", "ticket", "headers"} & set(saved["baseline"])
    assert upload(owner, endpoint, source, proof, **consent) == saved
    return saved, proof


def decisions(owner, peer, path, saved):
    record = dict(version=saved["version"], product="dev-005", choice="accept", owner="operator-1",
                  reason="Verify cost", plan="", target="280.00", action="Checked returns",
                  date="2026-03-10", proof="ref-demo-1", factors="Demand change", consent=True)
    owner.call(path + "record", dict(record, consent=False), expected=(422,))
    assert peer.call(path + "load", {}) == saved
    first = owner.call(path + "record", record)
    assert first["version"] != saved["version"] and len(first["records"]) == 1
    assert first["records"][0]["reviewOn"] == "2026-03-16"
    assert first["records"][0]["status"] == "pending"
    assert first["records"][0]["met"] is None and first["records"][0]["delta"] is None
    peer.call(path + "record", dict(record, proof="stale"), expected=(409,))
    assert owner.call(path + "record", dict(record, version=first["version"])) == first
    updated = peer.call(path + "record", dict(record, version=first["version"], proof="ref-demo-2"))
    assert [r["proof"] for r in updated["records"]] == ["ref-demo-1", "ref-demo-2"]
    assert [r["status"] for r in updated["records"]] == ["superseded", "pending"]
    assert updated["expires"] == saved["expires"] and updated == owner.call(path + "load", {})
    # Two real sessions submit different edits to the same revision. The single
    # preview slot may reject before the database compare-and-swap is reached.
    start = Barrier(2, timeout=10)

    def edit(client, ref):
        payload = dict(record, version=updated["version"], proof=ref)
        start.wait()
        return client.call(path + "record", payload, expected=(200, 409, 503))

    refs = ("parallel-1", "parallel-2")
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(edit, (owner, peer), refs))
    winner, = [i for i, result in enumerate(results) if result.get("version")]
    final, rejected = results[winner], results[1 - winner]
    assert rejected == {"detail": "weekly_changed"} or rejected == {"detail": "weekly_busy"}
    assert [r["proof"] for r in final["records"]] == ["ref-demo-1", "ref-demo-2", refs[winner]]
    assert final["expires"] == saved["expires"] and final["version"] != updated["version"]
    stale = dict(record, version=updated["version"], proof=refs[1 - winner])
    peer.call(path + "record", stale, expected=(409,))
    assert final == owner.call(path + "load", {}) == peer.call(path + "load", {})
    print("PASS concurrent session edits, one writer and stale retry refused", flush=True)
    return final


def weeks(client, path, saved, source):
    opts = {key: saved["baseline"][key] for key in ("rule", "basis", "currency", "zone")}
    opts.update(version=saved["version"], confirmed=True, nextAsOf="2026-03-16T10:00")
    endpoint = path + "next/csv"
    upload(client, endpoint, source, dict(opts, confirmed=False), 422)
    upload(client, endpoint, source, dict(opts, basis="net"), 422)
    reused = source.replace(b"next-5-0,", b"5/0,", 1)
    assert reused != source and upload(client, endpoint, reused, opts, 422) == {"detail": "weekly_duplicate"}
    assert client.call(path + "load", {}) == saved
    first = upload(client, endpoint, source, opts)
    assert first["expires"] == saved["expires"] and len(first["reports"]) == 1
    record = first["records"][-1]
    assert (record["status"], record["delta"], record["met"]) == ("observed", "630.50", None)
    assert record["late"] and not record["afterReport"]
    stale = opts.copy()
    opts.update(version=first["version"])
    assert upload(client, endpoint, source, opts) == first
    corrected = source.replace(b",1960,CNY,", b",1961,CNY,", 1)
    assert corrected != source
    upload(client, endpoint, corrected, stale, 409)
    revision = upload(client, endpoint, corrected, opts)
    assert revision["reports"][:-1] == first["reports"] and revision["expires"] == saved["expires"]
    report = revision["reports"][-1]
    item = next(i for i in report["items"] if i["product"] == "dev-005")
    assert [w["contribution"] for w in item["weeks"]] == ["-350.50", "279.00"]
    assert item["delta"] == "629.50" and revision["records"][-1]["met"] is None
    assert revision == client.call(path + "load", {})
    assert upload(client, endpoint, source, dict(opts, version=revision["version"])) == dict(revision, matchedRevision=1)
    assert client.call(path + "load", {}) == revision
    return revision


def exercise(profile):
    examples = preview.sample_files()
    email = uuid4().hex + "@example.com"
    with sync.web(profile):
        owner = sync.Browser(email)
        pid = sync.project(owner, "Weekly journal")
        base = "/product-api/v2/projects/" + pid
        tables = base + "/tables"
        path = tables + "/weekly-journal/"
        owner.call(path + "load", {}, expected=(404,))
    with sync.web(profile, weekly_examples=examples):
        preview.assets(examples)
        peer = owner.another(email)
        other = sync.Browser(uuid4().hex + "@example.com")
        other_project = sync.project(owner, "Other project")
        other_tables = tables.replace(pid, other_project)
        other_path = other_tables + "/weekly-journal/"
        saved, proof = save(owner, tables, examples[0])
        for client, headers, code in ((owner, {"Cookie": ""}, 401), (owner, {"X-CSRF-Token": ""}, 403),
                                      (owner, {"Origin": "https://other.example"}, 403), (other, {}, 404)):
            denied = client.call(path + "load", {}, expected=(code,), headers=headers)
            assert "baseline" not in denied and "dev-005" not in str(denied)
        assert owner.call(other_path + "load", {}) == EMPTY
        for client, root in ((owner, other_path), (peer, path)):
            upload(client, root + "save/csv", examples[0], proof, 409, **{"X-Retain": "summary-28d"})
        saved = decisions(owner, peer, path, saved)
        with profile.connections() as conn:
            raw, = conn.execute("SELECT data::text FROM product_facade.weekly_journal WHERE project_id=%s",
                                (UUID(pid),)).fetchone()
            assert not any(x in raw for x in (proof["receipt"], proof["ticket"], "RecordID", '"5/0"', email))
        for user in (peer, owner, other):
            preview.logout(user)
        print("PASS default disabled, explicit scope, source checks, account isolation, actions and edit history",
              flush=True)

    before = database(profile)
    sync.state.docker("restart", profile.container)
    sync.state.wait_database(profile)
    assert database(profile) > before
    with sync.web(profile, weekly_examples=examples):
        client = owner.another(email)
        assert client.call(path + "load", {}) == saved
        new = weeks(client, path, saved, examples[1])
        print("PASS PG17 restart, fresh login, matching scope, duplicate prevention and corrected report", flush=True)

        def remove(op, version):
            return client.call(path + op, dict(version=version, confirmed=True))

        client.call(path + "erase", dict(version=saved["version"], confirmed=True), expected=(409,))
        cleared = remove("forget-actions", new["version"])
        assert not cleared["records"] and cleared["baseline"] == saved["baseline"]
        assert cleared["reports"] == new["reports"] and cleared["expires"] == saved["expires"]
        assert remove("erase", cleared["version"]) == EMPTY and client.call(path + "load", {}) == EMPTY
        save(client, tables, examples[0])
        with profile.connections() as conn, conn.transaction():
            changed = conn.execute("UPDATE product_facade.weekly_journal SET expires=1 WHERE project_id=%s",
                                   (UUID(pid),))
            assert changed.rowcount == 1
        client.call(path + "load", {}, expected=(410,))
        assert client.call(path + "load", {}) == EMPTY
        save(client, tables, examples[0])
        row = next(r for r in client.projects() if r["project_id"] == pid)
        archived = client.call(base + "/trash", dict(expected_version=row["project_version"]))
        client.call(path + "load", {}, expected=(404,))
        client.call(base + "/restore", dict(expected_version=archived["project_version"]))
        client.call(path + "load", {}, expected=(410,))
        assert client.call(path + "load", {}) == EMPTY
        with profile.connections() as conn:
            assert conn.execute("SELECT count(*) FROM product_facade.weekly_journal").fetchone() == (0,)
        print("PASS stale erase refusal, action withdrawal, full erase, expiry and archive/restore purge", flush=True)

        # Revoke an active project separately. No archive flag can cause this denial.
        active, _ = save(client, other_tables, examples[0])
        assert client.call(other_path + "load", {}) == active
        with profile.connections() as conn, conn.transaction():
            changed = conn.execute("""
                UPDATE product_auth.project_owners SET state='revoked', revoked_at=clock_timestamp(),
                       authorization_version=authorization_version+1
                WHERE project_id=%s AND state='active'""", (UUID(other_project),))
            assert changed.rowcount == 1
        denial = client.call(other_path + "load", {}, expected=(404,))
        assert "baseline" not in denial and "dev-005" not in str(denial)
        client.call(other_path + "erase", dict(version=active["version"], confirmed=True), expected=(404,))
        assert all(row["project_id"] != other_project for row in client.projects())
        preview.logout(client)
        print("PASS active project owner revocation blocks reads and writes", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    try:
        preview.probe.check()
        port = sync.state.free(0)
        assert port > 20000
        origin = f"http://127.0.0.1:{port}"
        with patch.multiple(sync, PORT=port, ORIGIN=origin), patch.multiple(sync.Browser, port=port, origin=origin):
            with sync.disposable() as profile:
                database(profile)
                exercise(profile)
    except preview.probe.Blocked as exc:
        print("BLOCKED", exc)
        return 1
    except Exception as exc:
        # Never print credentials, response bodies, connection details or SQL on failure.
        frame = exc.__traceback__
        lines = []
        while frame:
            if frame.tb_frame.f_code.co_filename == __file__:
                lines.append(str(frame.tb_lineno))
            frame = frame.tb_next
        print("FAILED", type(exc).__name__, "verify_weekly_journal.py", " -> ".join(lines))
        if type(exc) is AssertionError and len(exc.args) == 1 and type(exc.args[0]) is tuple:
            pair = exc.args[0]
            if (len(pair) == 2 and type(pair[1]) is tuple
                    and all(type(n) is int and 100 <= n <= 599 for n in (pair[0], *pair[1]))):
                print("HTTP", pair[0], "expected", pair[1])
        return 1
    print("PASS disposable profile and PostgreSQL cleanup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
