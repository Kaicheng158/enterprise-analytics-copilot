"""Persistent synthetic UAT. Provision explicitly, reopen without migrations or secret rotation."""

from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import socket
import subprocess
import time

import psycopg
from psycopg import sql

from backend.product_facade.studio_profile import (
    HOME, HOST, ROLE, StudioProfile, private, profile_port, require,
)
from scripts.migrate import ROOT, apply_migrations, migration_files

LABEL = "local.eac.studio.uat"
DB_LABEL = "local.eac.studio.owner"
PLIST = "studio.plist"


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
            create_studio_table(conn)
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
            conn.execute("GRANT USAGE ON SCHEMA app_migrations TO studio_runtime")
            conn.execute("GRANT SELECT ON app_migrations.applied TO studio_runtime")


def initialize(root):
    """An interrupted initialization stays closed for inspection. Never adopt existing storage."""
    port = profile_port(root)
    free(port)
    image, = [line.split()[1] for line in (ROOT/"compose.yaml").read_text().splitlines()
              if line.strip().startswith("image: pgvector/pgvector:") and "@sha256:" in line]
    docker("image", "inspect", "--format", "{{.Id}}", image)
    if root == HOME:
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
    if root == HOME:
        write_once(root/PLIST, plistlib.dumps(job()).decode())
    config = asdict(profile)
    del config["root"]
    write_once(root/"instance.json", json.dumps(config))
    require(StudioProfile.load(root) == profile)
    return profile


def application(profile):
    from backend.auth.settings import LocalAuthSettings
    from backend.authorization import ProjectAuthorizationSettings
    from backend.local_product_facade_app import create_local_product_facade_app
    from backend.product_facade.models import ProductDatasetSettings, ProductFacadeSettings
    from pydantic import SecretStr

    with profile.connections() as conn:
        require(conn.execute("SELECT name,sha256 FROM app_migrations.applied ORDER BY name").fetchall()
                == [(n, digest) for n, _, digest in migration_files(ROOT/"migrations")])
    return create_local_product_facade_app(
        auth_settings=LocalAuthSettings(enabled=True, allowed_origin=profile.origin,
            cookie_name=profile.cookie, rate_limit_secret=SecretStr(profile.rate)),
        authorization_settings=ProjectAuthorizationSettings(enabled=True),
        product_settings=ProductFacadeSettings(enabled=True, allowed_origin=profile.origin),
        dataset_settings=ProductDatasetSettings(enabled=True, storage_root=str(profile.storage),
                                                idempotency_secret=SecretStr(profile.signing)),
        connection_factory=profile.connections, studio_profile=profile,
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


def job():
    return {
        "Label": LABEL,
        "ProgramArguments": [str(ROOT/"analytics-agent-env/bin/python"), "-B", "-m",
                             "scripts.studio_uat", "serve"],
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 15,
        "ProcessType": "Background",
        "Umask": 0o077,
        "EnvironmentVariables": {"PYTHONNOUSERSITE": "1"},
    }


def service(action):
    """Only manage this user's named launchd job. The database outlives the Web process."""
    from urllib.request import ProxyHandler, build_opener

    profile = StudioProfile.load(HOME)
    private(HOME/PLIST)
    require(plistlib.loads((HOME/PLIST).read_bytes()) == job())
    domain = f"gui/{os.getuid()}"
    target = domain+"/"+LABEL
    info = call("launchctl", "print", target, optional=True)
    if info:
        require(str(HOME/PLIST) in info)
    if action == "stop":
        require(info)
        call("launchctl", "bootout", target)
        return
    if action == "start":
        require(not info)
        free(8826)
        if check_container(profile) == "exited":
            docker("start", profile.container)
        wait_database(profile)
        with profile.connections():
            pass
        call("launchctl", "bootstrap", domain, str(HOME/PLIST))
    else:
        require(info and check_container(profile) == "running")
        with profile.connections():
            pass
    for _ in range(45 if action == "start" else 1):
        try:
            current = call("launchctl", "print", target)
            pid = re.search(r"(?m)^\s*pid = ([0-9]+)$", current)
            if not pid or call("/usr/sbin/lsof", "-nP", "-t", "-iTCP@127.0.0.1:8826",
                               "-sTCP:LISTEN", optional=True) != pid[1]:
                time.sleep(.5)
                continue
            opener = build_opener(ProxyHandler({}))
            with opener.open(profile.origin+"/auth-api/config", timeout=2) as result:
                require(json.load(result)["enabled"] is True)
            print(profile.origin+"/studio/", flush=True)
            return
        except OSError:
            time.sleep(.5)
    raise TimeoutError("Check user service")
