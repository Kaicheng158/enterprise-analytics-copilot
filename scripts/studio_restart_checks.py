"""P1 runs only against a fresh local synthetic instance. Never takes an existing profile."""
from contextlib import contextmanager
from decimal import Decimal
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from uuid import UUID, uuid4

from backend.datasets.private_storage import PrivateLocalBlobStore
from scripts import studio_state as state
from scripts.verify_history import project
from scripts.verify_regions import Client, PASSWORD, counts, data
from tests.db.test_product_dataset_upload import ProductDatasetUploadDatabaseTests as Fixtures


class Session(Client):
    origin = "http://127.0.0.1:8836"
    port = 8836

    def login(self):
        self.cookie = self.csrf = ""
        body = {"account": "owner@example.com", "password": PASSWORD}
        self.csrf = self.call("/auth-api/login", body)["csrf_token"]


@contextmanager
def fresh():
    with TemporaryDirectory(prefix="eac-studio-p1-") as directory:
        root = Path(directory).resolve()
        state.require(state.profile_port(root) == 8836)
        profile = state.initialize(root)
        try:
            yield profile
        finally:
            # Check immutable Docker id, labels, mount, owner and temporary path before disposal.
            state.require(profile.root == root and state.profile_port(profile.root) == 8836)
            state.require((root/"owner").read_text() == profile.instance)
            if state.check_container(profile) == "running":
                state.docker("stop", profile.container)
            state.require(state.check_container(profile) == "exited")
            state.docker("rm", profile.container)
            state.docker("volume", "rm", profile.volume)


class Web:
    proc = None

    def __init__(self, root):
        state.require(state.profile_port(root) == 8836)
        self.cmd = [sys.executable, "-B", "-m", "scripts.studio_uat", "check-web", str(root)]

    def rejected(self):
        result = subprocess.run(self.cmd, capture_output=True, timeout=12)
        assert result.returncode == 1 and b"Studio UAT stopped" in result.stdout

    def start(self):
        state.free(8836)
        self.proc = subprocess.Popen(self.cmd)
        for _ in range(100):
            assert self.proc.poll() is None
            client = HTTPConnection("127.0.0.1", 8836, timeout=2)
            try:
                client.request("GET", "/auth-api/config")
                result = client.getresponse()
                assert result.status == 200 and json.loads(result.read())["enabled"] is True
                return
            except OSError:
                time.sleep(.2)
            finally:
                client.close()
        raise TimeoutError("test Web")

    def stop(self, crash=False):
        if self.proc and self.proc.poll() is None:
            if crash:
                self.proc.kill()
            else:
                self.proc.terminate()
            code = self.proc.wait(timeout=20)
            assert code == -9 if crash else code in (0, -15)

    def restart(self, crash=False):
        self.stop(crash)
        self.start()


def browser(pid, uid):
    with TemporaryDirectory() as folder:
        result = subprocess.run(["node", "scripts/monthly_brief_browser.cjs", folder, "persistent"],
                                input=json.dumps(dict(pwd=PASSWORD, studio=dict(pid=pid, id=uid)))+"\n",
                                capture_output=True, text=True, timeout=135)
        if result.returncode:
            for line in result.stdout.splitlines():
                if line in ("login", "focus", "report", "history", "logs"):
                    print("Chrome stage", line)
        assert result.returncode == 0 and result.stdout.splitlines()[-1] == "reopened"


def exercise(profile, web, passed):
    root = profile.root
    assert state.StudioProfile.load(root) == profile and profile.origin == Session.origin
    assert state.check_container(profile) == "running"
    with profile.connections() as conn:
        assert conn.execute("SELECT current_database()").fetchone() == (profile.database,)
        assert conn.execute("SELECT rolsuper,rolcreatedb,rolcreaterole FROM pg_roles "
                            "WHERE rolname=current_user").fetchone() == (False, False, False)
    state.service("start", root)
    try:
        state.service("status", root)
        try:
            state.service("start", root)
        except (OSError, ValueError):
            pass
        else:
            raise AssertionError("duplicate managed Web")
        state.service("status", root)
    finally:
        state.service("stop", root)
    web.start()
    passed(1)
    try:
        state.initialize(root)
    except (OSError, ValueError):
        pass
    else:
        raise AssertionError("duplicate init")
    web.rejected()
    assert web.proc.poll() is None and state.StudioProfile.load(root) == profile
    passed(2)

    owner = Session(Fixtures)
    other = Session(Fixtures, "other@example.com")
    pid = project(owner, "Restart")
    base = f"/product-api/v2/projects/{pid}"
    url = base+"/studio"
    rows = data["sample"](0)
    new = [row.copy() for row in rows]
    next(row for row in new if row[-1] == "2024-01-01" and row[0] == "岭南")[1] = "710.15"
    a = owner.upload(pid, rows, "csv").split("/")[-2]
    b = owner.upload(pid, new, "xlsx").split("/")[-2]
    assert a != b
    passed(3)

    uid = str(uuid4())
    item = url+"/"+uid
    call = owner.call
    first = call(url, dict(id=uid, revision=a, question="销售趋势和异常月份"))
    assert first["facts"]["delta"] == "-71500"
    heat = call(item, dict(action="ask", question="热力图", version=1))
    assert heat["doc"]["focus"]["kind"] == "heat"
    assert call(item, dict(action="select", r=0, m=2, version=2))["facts"]["amount"] == "41000"
    both = call(item, dict(action="ask", question="对比两个版本", peer=b, version=3))
    assert both["facts"]["delta"] == "30015"
    before = call(item, dict(action="pin", version=4))
    assert before["doc"]["pins"][0]["focus"] == both["doc"]["focus"]
    assert [s["version"] for s in before["sources"]] == [1, 2]
    for s, raw in zip(before["sources"], (rows, new), strict=True):
        assert len(s["receipts"]) == 2
        for line, (name, value, day) in enumerate(raw[1:], 2):
            i, j = s["months"].index(day[:7]), s["regions"].index(name)
            assert s["lines"][i][j] == line and int(s["values"][i][j]) == Decimal(value)*100

    def unchanged():
        assert call(item) == before and call(url)["ids"] == [uid]
        counts(profile, 2)

    unchanged()
    passed(4)
    web.restart()
    owner.login()
    dataset = base+"/datasets/"
    assert call(base)["project_id"] == pid and all(call(dataset+r)["state"] == "ready" for r in (a, b))
    passed(5)
    unchanged()
    passed(6)
    assert state.check_container(profile) == "running"
    state.docker("restart", profile.container)
    state.wait_database(profile)
    owner.login()
    unchanged()
    passed(7)
    web.restart(crash=True)
    unchanged()
    passed(8)
    with profile.connections() as conn:
        assert conn.execute("UPDATE product_facade.studio_sessions SET version=version+1 "
                            "WHERE id=%s", (uid,)).rowcount == 1
        conn.close()
    unchanged()
    passed(9)
    for path in (url, item, dataset+a, dataset+b):
        other.call(path, expected=(404,))
    other.call(item, dict(action="pin", version=5), expected=(404,))
    assert pid not in json.dumps(other.call("/product-api/v2/workspace"))
    unchanged()
    passed(10)
    browser(pid, uid)
    unchanged()
    passed(11)

    def query(statement, *params):
        with profile.connections() as conn:
            return conn.execute(statement, params).fetchone()

    blobs = PrivateLocalBlobStore(profile.storage)
    files = [blobs._path(ref) for ref in query("""
        SELECT a.storage_ref,d.storage_ref FROM dataset_store.asset_revisions a
        JOIN dataset_store.dataset_revisions d ON (a.project_id,a.revision_id)=(d.project_id,d.asset_revision_id)
        WHERE d.dataset_revision_id=%s""", b)]
    size = sum(path.stat().st_size for path in files)
    web.stop()
    # Eliminate address contention as an explanation for the duplicate-init rejection.
    try:
        state.initialize(root)
    except ValueError:
        pass
    else:
        raise AssertionError("adopted existing instance")
    assert state.StudioProfile.load(root) == profile
    for path in [root/"instance.json", profile.storage/".instance", files[0]]:
        saved = root/"withheld"
        path.rename(saved)
        try:
            web.rejected()
            assert not path.exists()
        finally:
            saved.rename(path)
    marker = profile.storage/".instance"
    original = marker.read_text()
    try:
        marker.write_text("0"*64)
        web.rejected()
        assert marker.read_text() == "0"*64
    finally:
        marker.write_text(original)
    web.start()
    unchanged()
    passed(12)

    def quota():
        return query("SELECT used_bytes FROM dataset_store.projects")[0]

    def change(action):
        reply = call(base+"/retention/"+b, dict(action=action, confirm_revision=b))
        return reply["items"][0]["state"]

    def denied():
        assert call(url)["ids"] == [] and call(dataset+a)["state"] == "ready"
        for path in (item, dataset+b):
            call(path, expected=(404, 409))

    initial = quota()
    assert change("expire") == "expired"
    web.restart()
    denied()
    assert quota() == initial and all(p.exists() for p in files)
    passed(13)
    assert change("delete") == "deleted"
    web.restart()
    assert change("delete") == "deleted"
    denied()
    assert quota() == initial-size and not any(p.exists() for p in files)
    passed(14)
    web.stop()
    app = state.application(profile)
    principal = app.state.auth_service.require_principal(owner.cookie.split("=", 1)[1])[0]
    app.state.product_dataset_service._authorization.revoke_project(principal, UUID(pid))
    web.start()
    for session in (owner, other):
        for path in (url, item, dataset+a):
            session.call(path, expected=(404,))
    passed(15)
    counts(profile, 2)


def verify(path):
    state.require(__debug__)
    started = time.monotonic()
    done = []
    with path.open("x") as log:
        def record(**fields):
            seconds = round(time.monotonic()-started, 3)
            print(json.dumps(dict(gate="P1", seconds=seconds, **fields)), file=log, flush=True)
            print(seconds, fields, flush=True)

        def passed(number):
            assert number == len(done)+1 and time.monotonic()-started <= 600
            record(step=number, result="pass")
            done.append(number)

        try:
            with fresh() as profile:
                web = Web(profile.root)
                try:
                    exercise(profile, web, passed)
                finally:
                    web.stop()
            passed(16)
        except Exception as error:
            record(step=len(done)+1, result="hold", error=type(error).__name__)
            raise
