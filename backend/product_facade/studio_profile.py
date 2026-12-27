"""Identity and integrity checks for the opt-in local Studio UAT profile."""

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
from tempfile import gettempdir
from threading import local

import psycopg


HOME = Path.home() / "Library/Application Support/EAC-Studio-UAT"
TABLE_HOME = HOME.with_name("EAC-Studio-Tables")
PRACTICE_HOME = HOME.with_name("EAC-Studio-Practice")
PRACTICE_PORT = 18854
HOST = "127.0.0.1"
ROLE = "studio_runtime"


# Handlers using this slot are synchronous. They never yield control to an event loop.
_read = local()


@dataclass(repr=False)
class _ReportSlot:
    profile: "StudioProfile"
    idle: psycopg.Connection | None = None


def require(condition):
    if not condition:
        raise ValueError("Studio instance mismatch or unsafe state")


def private(path, directory=False):
    meta = path.lstat()
    require(path.resolve(strict=True) == path and meta.st_uid == os.getuid())
    require(stat.S_IMODE(meta.st_mode) == (0o700 if directory else 0o600))
    require(stat.S_ISDIR(meta.st_mode) if directory else stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1)


def profile_port(path):
    if path == PRACTICE_HOME:
        return PRACTICE_PORT
    if path == TABLE_HOME or (
        path.parent == Path(gettempdir()).resolve()
        and re.fullmatch(r"eac-studio-tables-[a-z0-9_]{8,32}", path.name)
    ):
        return 8846
    if path == HOME:
        return 8826
    require(path.parent == Path(gettempdir()).resolve()
            and re.fullmatch(r"eac-studio-p1-[a-z0-9_]{8,32}", path.name))
    return 8836


def durable_tables(root):
    return profile_port(root) in (8846, PRACTICE_PORT)


@dataclass(frozen=True, repr=False)
class StudioProfile:
    root: Path
    instance: str
    container: str
    port: int
    login: str
    signing: str
    rate: str

    @property
    def origin(self):
        return f"http://{HOST}:{profile_port(self.root)}"

    @property
    def database(self):
        return "eac_studio_" + self.instance

    @property
    def volume(self):
        return "eac-pg-" + self.instance

    @property
    def storage(self):
        return self.root / "private"

    @property
    def cookie(self):
        return "eac_uat_" + self.instance

    @property
    def binding(self):
        values = [1, self.instance, self.container, self.port, str(self.storage),
                  self.origin, self.cookie, self.rate, self.login]
        return hmac.digest(self.signing.encode(), json.dumps(values).encode(), "sha256").hex()

    @classmethod
    def load(cls, root):
        profile_port(root)
        private(root, True)
        settings = root / "instance.json"
        private(settings)
        instance = cls(root=root, **json.loads(settings.read_text()))
        require(re.fullmatch("[0-9a-f]{32}", instance.instance))
        for value in (instance.login, instance.signing, instance.rate, instance.container):
            require(re.fullmatch("[0-9a-f]{64}", value))
        require(15432 < instance.port < 65536)
        private(root / "owner")
        require((root / "owner").read_text() == instance.instance)
        private(instance.storage, True)
        private(instance.storage / "objects", True)
        marker = instance.storage / ".instance"
        private(marker)
        require(hmac.compare_digest(marker.read_text(), instance.binding))
        return instance

    @contextmanager
    def report_read(self):
        """One spare connection per synchronous report request, never shared across requests."""
        previous = getattr(_read, "slot", None)
        slot = _read.slot = _ReportSlot(self)
        try:
            yield
        finally:
            _read.slot = previous
            if slot.idle is not None:
                slot.idle.close()

    @contextmanager
    def connections(self):
        slot = getattr(_read, "slot", None)
        if slot is not None and slot.profile is not self:
            slot = None
        # Take it out before yielding. Nested transactions and fences use distinct sockets.
        if slot is not None and slot.idle is not None:
            conn, slot.idle = slot.idle, None
        else:
            kwargs = dict(host=HOST, hostaddr=HOST, dbname=self.database, port=self.port,
                          user=ROLE, connect_timeout=4)
            kwargs["password"] = self.login
            if slot is not None:
                # DISCARD ALL also drops server-side prepared statements.
                kwargs["prepare_threshold"] = None
            conn = psycopg.connect(**kwargs)
        try:
            with conn.transaction():
                require(conn.info.host == HOST and conn.info.dbname == self.database)
                record = conn.execute("SELECT binding FROM product_facade.studio_instance").fetchall()
                require(len(record) == 1 and hmac.compare_digest(record[0][0], self.binding))
            yield conn
            if slot is not None and slot.idle is None and not conn.closed:
                # Match a fresh checkout, including implicit transactions and session locks.
                conn.rollback()
                conn.autocommit = True
                conn.execute("DISCARD ALL", prepare=False)
                conn.autocommit = False
                slot.idle = conn
        finally:
            if slot is None or slot.idle is not conn:
                conn.close()

    def check_storage(self, ds, conn):
        require(StudioProfile.load(self.root) == self)
        require(conn.info.dbname == self.database and conn.info.host == HOST
                and conn.info.user == ROLE and conn.info.port == self.port)
        require(ds._settings.storage_root == str(self.storage)
                and ds._settings.idempotency_secret.get_secret_value() == self.signing)
        # Only ready pairs are required. Deletion may legitimately be half finished.
        rows = conn.execute("""
            SELECT a.storage_ref,a.source_bytes,a.source_sha256,d.storage_ref,d.dataset_bytes,d.blob_sha256
            FROM dataset_store.asset_revisions a JOIN dataset_store.dataset_revisions d
              ON (d.project_id,d.asset_revision_id)=(a.project_id,a.revision_id)
            WHERE a.state='ready' AND d.state='ready'
        """)
        for row in rows:
            for ref, size, digest in (row[:3], row[3:]):
                require(ds._persistence._blobs.verify(ref, size, digest))
        conn.execute("SELECT project,owner_id,id,version,data,signature,updated "
                     "FROM product_facade.studio_sessions LIMIT 0")
