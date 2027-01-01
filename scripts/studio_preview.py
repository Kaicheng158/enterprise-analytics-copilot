"""Verify one disposable PostgreSQL 17 Studio. Optionally keep its login page available."""

import argparse
import base64
from contextlib import closing
import csv
from decimal import Decimal
from hashlib import sha256
from http.client import HTTPConnection
import io
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import uuid4

from scripts import check_studio_docker as probe
from scripts import verify_studio_sync as sync
from scripts.verify_weekly import CHOICE, FIELDS, specimen, third_week, verify


def sample_files():
    def encode(rows):
        stream = io.StringIO(newline="")
        csv.writer(stream).writerows(rows)
        return stream.getvalue().encode("utf-8")

    return encode([FIELDS, *specimen(6, "action")]), encode(third_week())


def weekly(client, pid, peer):
    source, additional = sample_files()

    def post(who, op, opts, data, code=200, project=pid):
        path = f"/product-api/v2/projects/{project}/tables/weekly/csv/{op}"
        response = who.call(path, data, expected=(code,), headers={
            "Content-Type": "application/octet-stream", "X-Weekly": json.dumps(opts)
        })
        if code == 409:
            assert response == {"detail": "weekly_changed"}
        elif code == 404:
            assert set(response) == {"detail"} and set(response["detail"]) == {"code", "message"}
            assert response["detail"]["code"] == "brief_unavailable"
        return response

    scope = post(client, "inspect", {}, source)
    choices = dict(CHOICE, ticket=scope["ticket"], until=scope["until"], confirmed=True)
    result = post(client, "check", choices, source)
    proof = dict(choices, receipt=result["receipt"])
    evidence = post(client, "evidence", proof, source)
    assert evidence["sourceSHA256"] == sha256(source).hexdigest()
    assert all(evidence[key] == value for key, value in result.items())
    verify(specimen(6, "action"), evidence, [
        ("dev-000", "opportunity", Decimal("140.00")),
        ("dev-005", "risk", Decimal("350.50")),
    ], "findings")
    follow = dict(proof, nextFormat="csv", nextConfirmed=True,
                  nextAsOf="2026-03-16T10:00", split=len(source))
    # A second login by the same user can open the project but cannot replay this ticket.
    post(peer, "evidence", proof, source, 409)
    post(peer, "followup", follow, source + additional, 409)
    review = post(client, "followup", follow, source + additional)
    assert review["receipt"] == proof["receipt"] and review["nextRows"] == 42
    assert review["nextRevision"] == sha256(additional).hexdigest()[:12]
    assert len(review["items"]) == 6 and review["followupReceipt"]
    item = next(i for i in review["items"] if i["product"] == "dev-005")
    assert (item["baseline"]["contribution"], item["current"]["contribution"]) == ("-350.50", "280.00")
    assert sum(Decimal(i["current"]["contribution"]) for i in review["items"]) == Decimal("1190.00")

    # Hold the account, session and cutoff fixed while changing one boundary at a time.
    other = sync.project(client, "Different scope")
    assert other != pid
    changed = source.replace(b"dev-005", b"dev-006", 1)
    assert sum(x != y for x, y in zip(source, changed, strict=True)) == 1

    def reject(code, project=pid, data=source):
        post(client, "evidence", proof, data, code, project)
        post(client, "followup", follow, data + additional, code, project)

    reject(409, project=other)
    reject(409, data=changed)
    base = "/product-api/v2/projects/" + pid
    entry = next(row for row in peer.projects() if row["project_id"] == pid)
    archived = peer.call(base + "/trash", dict(expected_version=entry["project_version"]))
    assert archived["trashed"]
    reject(404)
    print("PASS weekly source, cross-project and archive checks", flush=True)
    restored = peer.call(base + "/restore", dict(expected_version=archived["project_version"]))
    assert not restored["trashed"] and restored["project_version"] > entry["project_version"]
    print("Checking pre-archive evidence and follow-up after restore", flush=True)
    reject(409)
    fresh = post(client, "inspect", {}, source)
    assert fresh["ticket"] != scope["ticket"]
    confirmed = dict(choices, ticket=fresh["ticket"], until=fresh["until"])
    again = post(client, "check", confirmed, source)
    assert again["items"] == result["items"] and again["receipt"] != result["receipt"]
    recovered = post(client, "evidence", dict(confirmed, receipt=again["receipt"]), source)
    assert recovered["records"] == evidence["records"]
    print("PASS weekly project, source, archive and fresh confirmation boundaries", flush=True)


def read_http(method, path, expected, headers=None):
    with closing(HTTPConnection("127.0.0.1", sync.PORT, timeout=8)) as connection:
        connection.request(method, path, headers={"Origin": sync.ORIGIN, **(headers or {})})
        response = connection.getresponse()
        data = response.read()
        assert response.status == expected, (path, response.status, expected)
        return data


def assets(examples=None):
    shell = read_http("GET", "/studio/", 200)
    assert b'studio-projects' in shell and b'local-tables" content="persistent"' in shell
    assert b'studio-hybrid' not in shell
    if examples is None:
        assert b'weekly-examples' not in shell and b'weekly-monitor' not in shell and b'weekly-mail' not in shell
    else:
        assert b'<meta name="weekly-monitor" content="project">' in shell
        assert b'<meta name="weekly-mail" content="preview">' in shell
        payload = b".".join(base64.b64encode(data) for data in examples)
        assert b'<meta name="weekly-examples" content="' + payload + b'">' in shell
    for path in ("/app.js", "/session-write.js", "/auth-line.js", "/auth-scene.js",
                 "/studio/app.js", "/studio/workbench.js", "/studio/tables.js",
                 "/studio/table-labels.js", "/studio/raw.css", "/studio/weekly.js",
                 "/studio/weekly-review.js", "/studio/weekly-journal.js", "/studio/weekly-insights.js", "/studio/weekly-fields.js",
                 "/studio/weekly-reminder.js", "/studio/weekly-monitor.js", "/studio/weekly-mail.js", "/studio/weekly.css"):
        root = sync.state.ROOT / "frontend"
        local = root / path[1:] if path.startswith("/studio/") else root / "workspace" / path[1:]
        assert read_http("GET", path, 200) == local.read_bytes(), path
    assert json.loads(read_http("GET", "/auth-api/config", 200))["enabled"] is True
    read_http("GET", "/auth-api/session", 401)


def logout(client):
    headers = {"Cookie": client.cookie, "X-CSRF-Token": client.csrf}
    assert not read_http("POST", "/auth-api/logout", 204, headers)
    client.call("/auth-api/session", expected=(401,))
    client.call(sync.INDEX, expected=(401,))


def database(profile):
    if sync.PORT in (18856, 18857):
        from backend.local_tables.weekly_store import disposable
        assert isinstance(profile.root, Path) and disposable(profile.root)
    else:
        assert sync.PORT in (18847, 18848, 18849, 18851, 18852, 18853, 18854, 18855)
    assert profile.origin == sync.ORIGIN == f"http://127.0.0.1:{sync.PORT}"
    assert sync.state.StudioProfile.load(profile.root) == profile
    assert sync.state.check_container(profile) == "running"
    image = sync.state.docker("inspect", "--type=container", "--format", "{{.Config.Image}}", profile.container)
    assert image == probe.image_pin()
    with profile.connections() as conn:
        assert conn.info.server_version // 10000 == 17
        assert conn.info.user == sync.state.ROLE and conn.info.dbname == profile.database
        assert conn.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchall() == [("0.8.7",)]
        assert conn.execute("SELECT rolsuper,rolcreatedb,rolcreaterole FROM pg_roles "
                            "WHERE rolname=current_user").fetchone() == (False, False, False)
        applied = conn.execute("SELECT name,sha256 FROM app_migrations.applied ORDER BY name").fetchall()
        assert applied == [(name, sha) for name, _, sha in sync.state.migration_files(sync.state.ROOT/"migrations")]
        return conn.execute("SELECT pg_postmaster_start_time()").fetchone()[0]


def check_login(profile):
    email = uuid4().hex + "@example.com"
    with sync.web(profile):
        assets()
        owner = sync.Browser(email)
        assert owner.cookie.startswith(profile.cookie + "=")
        owner.call("/auth-api/login", dict(account=email, password=secrets.token_urlsafe(28)), expected=(401,))
        peer = owner.another(email)
        previous = owner.csrf
        view = owner.call("/auth-api/session")
        owner.csrf = view["csrf_token"]
        assert owner.csrf != previous
        assert view["user"]["account"] == email
        read_http("POST", "/auth-api/logout", 403, {"Cookie": owner.cookie, "X-CSRF-Token": previous})
        pid = sync.project(owner, "Weekly checks")
        assert peer.projects() == owner.projects() and peer.projects()[0]["project_id"] == pid
        weekly(owner, pid, peer)
        logout(owner)
        assert peer.projects()[0]["project_id"] == pid
        logout(peer)
    print("PASS session rotation, logout, two sessions, project and weekly evidence", flush=True)

    # Web has exited. Re-check the disposable identity, mount and volume immediately before restart.
    before = database(profile)
    sync.state.docker("restart", profile.container)
    sync.state.wait_database(profile)
    assert database(profile) > before
    with sync.web(profile):
        owner.call("/auth-api/session", expected=(401,))
        restored = owner.another(email)
        assert restored.projects()[0]["project_id"] == pid
        fresh = restored.call("/auth-api/session")
        assert fresh["user"] == view["user"]
        restored.csrf = fresh["csrf_token"]
        logout(restored)
    print("PASS database restart, fresh login and persistent project", flush=True)


def preview(profile):
    from backend.auth.signup import Registration
    # API credentials are never loaded in local mode or in gate tests.
    provider = None
    if sync.PORT == 18853:
        from backend.local_tables.brevo_delivery import load_config
        provider = load_config()
    signup = Registration(profile, provider)
    examples = sample_files()
    with TemporaryDirectory(prefix="eac-preview-csv-") as folder, sync.web(
            profile, weekly_examples=examples, registration=signup):
        assets(examples)
        for name, data in zip(("two-weeks.csv", "third-week.csv"), examples, strict=True):
            (Path(folder) / name).write_bytes(data)
        print("READY", sync.ORIGIN + "/studio/", flush=True)
        print("Brevo owner delivery enabled. Use the configured mailbox only." if provider else
              "Use a fictional address. Mail stays on this device.", flush=True)
        print("Synthetic CSV folder", folder, flush=True)
        print("No model calls. Ctrl+C removes this temporary profile and database.", flush=True)
        while True:
            time.sleep(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help="Keep the verified, temporary Studio open")
    instance = parser.add_mutually_exclusive_group()
    instance.add_argument("--secondary", action="store_const", dest="port", const=18848,
                          help="Use a separate disposable demo on port 18848")
    instance.add_argument("--import-preview", action="store_const", dest="port", const=18849,
                          help="Use a separate disposable import demo on port 18849")
    instance.add_argument("--mail-preview", action="store_const", dest="port", const=18851,
                          help="Use a separate disposable mailbox demo on port 18851")
    instance.add_argument("--registration-preview", action="store_const", dest="port", const=18852,
                          help="Registration and local inbox only on port 18852")
    instance.add_argument("--brevo-preview", action="store_const", dest="port", const=18853,
                          help="LIVE emails to the configured owner only on port 18853")
    instance.add_argument("--decision-preview", action="store_const", dest="port", const=18854,
                          help="Local product analysis with a simulated inbox on port 18854")
    instance.add_argument("--enterprise-preview", action="store_const", dest="port", const=18856,
                          help="Operating rules lab, synthetic files and local inbox on port 18856")
    args = parser.parse_args(argv)
    if args.port == 18853:
        from backend.local_tables.brevo_delivery import load_config, BrevoConfigError
        try:
            load_config()
        except BrevoConfigError:
            print("BLOCKED Brevo requires local setup. Run python -m scripts.configure_brevo first.")
            return 1
    if args.port is not None:
        origin = f"http://127.0.0.1:{args.port}"
        with patch.multiple(sync, PORT=args.port, ORIGIN=origin), \
                patch.multiple(sync.Browser, port=args.port, origin=origin):
            return run(args.serve)
    return run(args.serve)


def run(serve):
    if not __debug__:
        raise RuntimeError("Assertions required")
    stage = "Docker prerequisites"
    try:
        probe.check()
        stage = "isolated PostgreSQL startup on loopback"
        sync.state.free(sync.PORT)
        with sync.disposable() as profile:
            stage = "PG17 identity, permissions and migrations"
            database(profile)
            print("PASS PostgreSQL 17, pgvector 0.8.7 and migration checksums", flush=True)
            stage = "project sync, file import, reports, retention and revocation"
            sync.exercise(profile)
            stage = "sign-in, weekly review and database restart"
            check_login(profile)
            if serve:
                stage = "local preview"
                preview(profile)
            stage = "disposable database cleanup"
    except probe.Blocked as exc:
        print("BLOCKED", exc)
        return 1
    except KeyboardInterrupt:
        print("Stopped by operator")
        return 130
    except Exception as exc:
        # Keep a diagnostic location but never echo bodies, credentials, SQL or Docker errors.
        frame = exc.__traceback__
        location = ""
        while frame:
            path = Path(frame.tb_frame.f_code.co_filename)
            if path.parent == sync.state.ROOT / "scripts":
                location = f"{path.name} line {frame.tb_lineno}"
            frame = frame.tb_next
        print("FAILED", stage, type(exc).__name__, location)
        if (location.startswith("verify_studio_sync.py") and isinstance(exc, AssertionError)
                and len(exc.args) == 1 and type(exc.args[0]) is int and 400 <= exc.args[0] <= 599):
            print("HTTP", exc.args[0])
        return 1
    print("PASS disposable Studio verification and cleanup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
