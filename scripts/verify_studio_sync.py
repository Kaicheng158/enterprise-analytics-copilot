"""Account changes, retention and preview in a fresh loopback PostgreSQL instance."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import copy
from pathlib import Path
from tempfile import gettempdir
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch
from uuid import UUID, uuid4

import uvicorn

from backend.local_tables.routes import load, write
from scripts.local_tables import isolated, state
from scripts.verify_tables import LocalSession, project
from tests.test_studio_live import fixture

INDEX = "/product-api/v2/studio/projects"
PORT = 18847
ORIGIN = f"http://127.0.0.1:{PORT}"


class Browser(LocalSession):
    port, origin = PORT, ORIGIN

    def another(self, email):
        other = copy(self)
        other.cookie = other.csrf = ""
        other.csrf = other.call("/auth-api/login", dict(account=email, password=self.login_key))["csrf_token"]
        assert other.cookie and other.cookie != self.cookie
        return other

    def projects(self):
        return self.call(INDEX)["projects"]


@contextmanager
def web(profile):
    with state.exclusive(profile.root):
        state.free(PORT)
        app = state.application(profile, local_tables=True)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT,
                                proxy_headers=False, access_log=False, log_level="error"))
        worker = Thread(target=server.run, daemon=True)
        worker.start()
        try:
            for _ in range(160):
                if server.started:
                    break
                sleep(.05)
            assert server.started and worker.is_alive()
            yield
        finally:
            server.should_exit = True
            worker.join(20)
            assert not worker.is_alive()


def ready(client, path, expected="ready"):
    deadline = monotonic() + 45
    while monotonic() < deadline:
        stage = client.call(path)["stage"]
        if stage == expected:
            return
        assert stage not in ("failed", "review"), stage
        sleep(.15)
    raise TimeoutError("Synthetic file")


def exercise(profile):
    email = uuid4().hex + "@example.com"
    with web(profile):
        a = Browser(email)
        b = a.another(email)
        other = Browser(uuid4().hex + "@example.com")
        assert all(c.cookie.startswith(profile.cookie + "=") for c in (a, b, other))
        pid = project(a, "Original")
        base = "/product-api/v2/projects/" + pid
        initial, = b.projects()
        assert a.projects() == [initial] and other.projects() == []
        assert initial["project_id"] == pid and not initial["trashed"]
        old = dict(expected_version=initial["project_version"])
        rename = dict(old, name="Sales")
        for code, headers in [(401, {"Cookie": ""}), (403, {"X-CSRF-Token": ""}),
                              (403, {"Origin": "https://another.example"})]:
            a.call(base + "/rename", rename, headers=headers, expected=(code,))
        for bad in ["", " ", "x" * 121, "x\n", "\u202e", "\ufb03" * 80, False]:
            a.call(base + "/rename", dict(old, name=bad), expected=(422,))
        for bad in [dict(old, user_id=pid), dict(expected_version=True), {}, dict(old, name="x")]:
            a.call(base + "/trash", bad, expected=(422,))
        for action, data in [("rename", rename), ("trash", old), ("restore", old)]:
            other.call(base + "/" + action, data, expected=(404,))
        assert a.projects() == [initial]

        def edit(client, name):
            return client.call(base + "/rename", dict(old, name=name), expected=(200, 409))

        with ThreadPoolExecutor(2) as workers:
            results = list(workers.map(edit, [a, b], ["Sales one", "销售二"]))
        winner, = [r for r in results if r.get("project_id") == pid]
        loser, = [r for r in results if r.get("detail") == "project_changed"]
        assert winner["project_version"] > old["expected_version"]
        assert a.projects() == b.projects() == [winner]
        b.call(base + "/trash", old, expected=(409,))
        changed = b.call(base + "/rename", dict(expected_version=winner["project_version"], name="  Ａ  销售  "))
        assert a.call(base)["name"] == changed["name"] == "A 销售"
        print("Identity, concurrent edit, stale version and name checks passed", flush=True)

        uid = uuid4()
        path = base + "/tables/" + str(uid)
        a.call(path + "/upload/csv?prepare=true", b"Date,Region,Revenue\n2023-01-01,Delta,9\n")
        ready(a, path)
        page = b.call(path + "/preview")
        assert page["rows"] == [["Date", "Region", "Revenue"], ["2023-01-01", "Delta", "9"]]
        for query in ["?sheet=-1", "?offset=-1", "?column=64", "?limit=51"]:
            b.call(path + "/preview" + query, expected=(422,))
        report = a.call(path + "/ask", dict(text="Delta revenue"))
        assert report["panels"][0]["value"] == "9.00"
        other.call(path + "/preview", expected=(404,))
        xlsx = profile.root / "synthetic.xlsx"
        fixture(xlsx)
        book = base + "/tables/" + str(uuid4())
        a.call(book + "/upload/xlsx?prepare=true", xlsx.read_bytes())
        ready(b, book, "choose")
        original = b.call(book + "/preview?sheet=1&offset=50")
        assert original["rows"][0][:3] == ["2025-05-01", "B", "20"] and len(original["rows"]) == 23
        a.call(book + "/select", dict(indexes=[0, 1]))
        ready(b, book)
        assert b.call(book + "/preview?sheet=1&offset=50")["rows"] == original["rows"]

        archived = a.call(base + "/trash", dict(expected_version=changed["project_version"]))
        assert archived["trashed"] and b.projects() == [archived]
        assert not b.call("/product-api/v2/workspace")["projects"]
        restore = dict(expected_version=archived["project_version"])
        b.call(base + "/rename", dict(restore, name="Cannot edit"), expected=(409,))
        other.call(base + "/restore", restore, expected=(404,))
        for endpoint in [base, base + "/tables", path + "/preview", book + "/preview", path + "/history"]:
            b.call(endpoint, expected=(404,))
        print("Original CSV, workbook pages, archived files and reports passed", flush=True)

    with web(profile):
        c = a.another(email)
        assert c.projects() == [archived]
        restored = c.call(base + "/restore", restore)
        assert not restored["trashed"] and a.projects() == [restored]
        c.call(base + "/trash", old, expected=(409,))
        assert c.call(path + "/preview") == page and c.call(path + "/history")["reply"] == report
        assert c.call(book + "/preview?sheet=1&offset=50")["rows"] == original["rows"]
        c.call(book + "/delete", {})
        c.call(book + "/preview", expected=(404,))
        meta = profile.root / "tables" / uid.hex / "meta"
        write(meta, dict(load(meta), until=0))
        b.call(path + "/preview", expected=(404,))
        archived = b.call(base + "/trash", dict(expected_version=restored["project_version"]))
        with profile.connections() as conn, conn.transaction():
            conn.execute("""UPDATE product_auth.project_owners SET state='revoked',
                         revoked_at=clock_timestamp(), authorization_version=authorization_version+1
                         WHERE project_id=%s""", (UUID(pid),))
        assert not a.projects()
        a.call(base + "/restore", dict(expected_version=archived["project_version"]), expected=(404,))
        print("Restart, restore, original history, deletion, expiry and revoked owner passed", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    # A new isolated profile exercises persistent semantics without binding an existing port.
    free = state.free

    def origin(profile):
        assert profile.root.parent == Path(gettempdir()).resolve()
        assert profile.root.name.startswith("eac-studio-tables-")
        return ORIGIN

    with patch.object(state, "free", lambda n: free(PORT if n == 8846 else n)), \
            patch.object(state.StudioProfile, "origin", property(origin)), \
            patch.dict("os.environ", EAC_STUDIO_HYBRID="0", EAC_STUDIO_LIVE="0"), \
            isolated(persistent=True) as profile:
        assert profile.origin == ORIGIN
        exercise(profile)


if __name__ == "__main__":
    main()
