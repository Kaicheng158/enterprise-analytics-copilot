"""Persistent synthetic UAT. Provision explicitly, reopen without migrations or secret rotation."""

from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import json
import os
from pathlib import Path
import signal
from tempfile import gettempdir
import secrets
import socket
import subprocess
import time

import psycopg
from psycopg import sql

from backend.product_facade.studio_profile import (
    HOME, TABLE_HOME, PRACTICE_HOME, HOST, ROLE, StudioProfile, private, profile_port, require,
)
from scripts.migrate import ROOT, apply_migrations, migration_files

DB_LABEL = "local.eac.studio.owner"


def call(*args, env=None, optional=False):
    result = subprocess.run(args, capture_output=True, text=True, env=env, timeout=60)
    if not optional:
        require(result.returncode == 0)
    return result.stdout.strip()


def docker(*args, env=None):
    require(not os.getenv("DOCKER_HOST") and not os.getenv("DOCKER_CONTEXT"))
    endpoint = call("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
    require(endpoint.startswith("unix:///"))
    return call("docker", *args, env=env)


def write_once(path, text):
    with path.open("x", encoding="utf-8") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(text)
        stream.flush()
        os.fsync(stream.fileno())


def free(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, port))
        return sock.getsockname()[1]


def check_container(profile):
    template = ('{{.Id}} {{index .Config.Labels "'+DB_LABEL+'"}} '
                '{{range .Mounts}}{{.Name}}:{{.Destination}}{{end}} {{.State.Status}}')
    parts = docker("inspect", "--type=container", "--format", template, profile.container).split()
    require(parts[:3] == [profile.container, profile.instance,
                           profile.volume+":/var/lib/postgresql/data"] and len(parts) == 4)
    require(docker("volume", "inspect", "--format", '{{index .Labels "'+DB_LABEL+'"}}',
                   profile.volume) == profile.instance)
    return parts[3]


def wait_database(profile):
    for _ in range(60):
        try:
            if (docker("port", profile.container, "5432/tcp") == f"{HOST}:{profile.port}"
                    and docker("exec", profile.container, "pg_isready", "-h", HOST, "-U", "postgres",
                               "-d", profile.database).endswith("accepting connections")):
                return
        except ValueError:
            pass
        time.sleep(.5)
    raise TimeoutError("Local PostgreSQL unavailable")


def provision(profile, bootstrap):
    from backend.product_facade.studio import create_studio_table

    args = dict(host=HOST, hostaddr=HOST, port=profile.port, user="postgres",
                dbname=profile.database, autocommit=True, connect_timeout=5)
    args["password"] = bootstrap
    with psycopg.connect(**args) as conn:
        require(conn.execute("SELECT current_database()").fetchone() == (profile.database,))
        apply_migrations(conn)
        with conn.transaction():
            from backend.auth.recovery import enable_schema
            enable_schema(conn)
            create_studio_table(conn)
            from backend.local_tables import weekly_store
            weekly_store.provision(conn, profile.root)
            if weekly_store.rehearsal(profile.root):
                from backend.local_tables import weekly_mail, weekly_monitor
                weekly_monitor.provision(conn)
                weekly_mail.provision(conn)
                if weekly_store.operating_lab(profile):
                    from backend.local_tables import enterprise_vault
                    enterprise_vault.provision(conn)
                from backend.auth import signup
                signup.provision(conn)
            if profile.root == PRACTICE_HOME or profile_port(profile.root) in (8836, 8846):
                from backend.local_tables.scope_journal import provision as provision_scope
                provision_scope(conn)
            conn.execute("CREATE TABLE product_facade.studio_instance(binding text PRIMARY KEY)")
            conn.execute("INSERT INTO product_facade.studio_instance VALUES (%s)", (profile.binding,))
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(ROLE), sql.Literal(profile.login)))
            for schema in ("product_facade", "dataset_store", "agent_runtime", "product_auth"):
                conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                    sql.Identifier(schema), sql.Identifier(ROLE)))
                conn.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {} TO {}")
                             .format(sql.Identifier(schema), sql.Identifier(ROLE)))
                conn.execute(sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA {} TO {}")
                             .format(sql.Identifier(schema), sql.Identifier(ROLE)))
            conn.execute("REVOKE INSERT, UPDATE, DELETE ON product_facade.studio_instance FROM studio_runtime")
            if profile.root == PRACTICE_HOME or profile_port(profile.root) in (8836, 8846):
                conn.execute("GRANT USAGE ON SCHEMA table_scope TO studio_runtime")
                conn.execute("GRANT SELECT, INSERT, UPDATE (state,response,checksum) ON table_scope.insight_mock_calls "
                             "TO studio_runtime")
            conn.execute("GRANT USAGE ON SCHEMA app_migrations TO studio_runtime")
            conn.execute("GRANT SELECT ON app_migrations.applied TO studio_runtime")
            if weekly_store.rehearsal(profile.root):
                from backend.local_tables import weekly_feed
                weekly_feed.provision(conn)


def initialize(root):
    """An interrupted initialization stays closed for inspection. Never adopt existing storage."""
    port = profile_port(root)
    free(port)
    image, = [line.split()[1] for line in (ROOT/"compose.yaml").read_text().splitlines()
              if line.strip().startswith("image: pgvector/pgvector:") and "@sha256:" in line]
    docker("image", "inspect", "--format", "{{.Id}}", image)
    if root in (HOME, TABLE_HOME, PRACTICE_HOME):
        root.mkdir(mode=0o700)
    private(root, True)
    require(not any(root.iterdir()))
    instance = secrets.token_hex(16)
    db_port = free(0)
    require(db_port > 15432 and db_port not in (8816, 8826, 8836))
    bootstrap = secrets.token_hex(32)
    volume = "eac-pg-" + instance
    label = DB_LABEL+"="+instance
    write_once(root/"owner", instance)
    require(volume not in docker("volume", "ls", "-q").splitlines())
    docker("volume", "create", "--label", label, volume)
    require(docker("volume", "inspect", "--format", '{{index .Labels "'+DB_LABEL+'"}}', volume) == instance)
    env = dict(os.environ)
    env["POSTGRES_PASSWORD"] = bootstrap
    container = docker("run", "-d", "--pull=never", "--label", label,
                       "--name", "eac-studio-"+instance, "--restart",
                       "unless-stopped" if root == HOME else "no",
                       "--mount", f"type=volume,source={volume},target=/var/lib/postgresql/data",
                       "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB=eac_studio_"+instance,
                       "-p", f"{HOST}:{db_port}:5432", image, env=env)
    profile = StudioProfile(root, instance, container, db_port, *[secrets.token_hex(32) for _ in range(3)])
    require(check_container(profile) == "running")
    wait_database(profile)
    profile.storage.mkdir(mode=0o700)
    (profile.storage/"objects").mkdir(mode=0o700)
    write_once(profile.storage/".instance", profile.binding)
    provision(profile, bootstrap)
    config = asdict(profile)
    del config["root"]
    write_once(root/"instance.json", json.dumps(config))
    require(StudioProfile.load(root) == profile)
    return profile


def application(profile, *, local_tables=False, registration=None, practice_deepseek=False):
    from backend.auth.settings import LocalAuthSettings
    from backend.authorization import ProjectAuthorizationSettings
    from backend.local_product_facade_app import create_local_product_facade_app
    from backend.product_facade.models import ProductDatasetSettings, ProductFacadeSettings
    from pydantic import SecretStr

    with profile.connections() as conn:
        require(conn.execute("SELECT name,sha256 FROM app_migrations.applied ORDER BY name").fetchall()
                == [(n, digest) for n, _, digest in migration_files(ROOT/"migrations")])
        recovery = conn.execute(
            "SELECT to_regclass('product_auth.saved_codes_v1') IS NOT NULL"
        ).fetchone()[0]
    return create_local_product_facade_app(
        auth_settings=LocalAuthSettings(enabled=True, offline_recovery=recovery, allowed_origin=profile.origin,
            cookie_name=profile.cookie, rate_limit_secret=SecretStr(profile.rate)),
        authorization_settings=ProjectAuthorizationSettings(enabled=True),
        product_settings=ProductFacadeSettings(enabled=True, allowed_origin=profile.origin),
        dataset_settings=ProductDatasetSettings(enabled=True, storage_root=str(profile.storage),
                                                idempotency_secret=SecretStr(profile.signing)),
        connection_factory=profile.connections, studio_profile=profile, local_tables=local_tables,
        registration=registration, practice_deepseek=practice_deepseek,
        retention_enabled=True, brief_enabled=True, region_enabled=True, studio_enabled=True,
    )


@contextmanager
def exclusive(root):
    with (root/"owner").open("r") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def serve(root):
    import uvicorn

    profile = StudioProfile.load(root)
    with exclusive(root):
        free(profile_port(root))
        app = application(profile)
        uvicorn.run(app, host=HOST, port=profile_port(root), access_log=False, proxy_headers=False,
                    log_level="warning")


def listener(profile):
    """Only recognize a loopback listener that also holds this private profile open."""
    port = profile_port(profile.root)
    pid = call("/usr/sbin/lsof", "-nP", "-t", f"-iTCP@{HOST}:{port}", "-sTCP:LISTEN", optional=True)
    if not pid:
        return None
    require(pid.isdecimal() and int(pid) > 1)
    require(call("/usr/sbin/lsof", "-a", "-t", "-p", pid, str(profile.root/"owner")) == pid)
    return int(pid)


def service(action, root=HOME):
    """Manage only the direct Web process. No shell or login item is involved."""
    from urllib.request import ProxyHandler, build_opener

    profile = StudioProfile.load(root)
    port = profile_port(root)
    if action == "stop":
        pid = listener(profile)
        require(pid is not None)
        os.kill(pid, signal.SIGTERM)
        for _ in range(40):
            time.sleep(.25)
            if listener(profile) is None:
                return
        raise TimeoutError("Web shutdown")

    child = None
    if action == "start":
        free(port)
        with exclusive(root):
            if check_container(profile) == "exited":
                docker("start", profile.container)
            wait_database(profile)
            with profile.connections():
                pass
        mode = ["serve"] if root == HOME else ["check-web", str(root)]
        child = subprocess.Popen(
            [str(ROOT/"analytics-agent-env/bin/python"), "-B", "-m", "scripts.studio_uat", *mode],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            cwd=ROOT, close_fds=True, start_new_session=True,
            env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                 "TMPDIR": gettempdir(), "PYTHONNOUSERSITE": "1"},
        )
    else:
        require(action == "status" and check_container(profile) == "running")
        with profile.connections():
            pass
    try:
        for _ in range(60 if child else 1):
            require(child is None or child.poll() is None)
            pid = listener(profile)
            if pid is None:
                time.sleep(.5)
                continue
            require(child is None or pid == child.pid)
            opener = build_opener(ProxyHandler({}))
            with opener.open(profile.origin+"/auth-api/config", timeout=3) as result:
                require(json.load(result)["enabled"] is True)
            print(profile.origin+"/studio/", flush=True)
            return
        raise TimeoutError("Web startup")
    except BaseException:
        if child and child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
        raise
