"""Account changes, retention, previews and cleaned exports in a fresh loopback instance."""

import csv
import io
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from copy import copy
from http.client import HTTPConnection
from pathlib import Path
from tempfile import gettempdir
from threading import Thread
from time import monotonic, sleep
from unittest.mock import patch
from uuid import UUID, uuid4
from zipfile import ZipFile

import uvicorn

from backend.local_tables.reader import catalog, tables
from backend.local_tables.routes import load, write
from scripts.local_tables import isolated, state
from scripts.verify_table_brief import workbook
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

    def download(self, path, mime):
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=20)) as conn:
            conn.request("GET", path, headers={"Origin": self.origin, "Cookie": self.cookie})
            response = conn.getresponse()
            assert response.status == 200, response.status
            assert response.headers.get_content_type() == mime
            assert response.headers.get_content_disposition() == "attachment"
            assert response.headers["Cache-Control"] == "no-store"
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            return response.read()


@contextmanager
def web(profile, *, weekly_examples=None, registration=None):
    with state.exclusive(profile.root):
        state.free(PORT)
        app = state.application(profile, local_tables=True, registration=registration)
        if weekly_examples is not None:
            assert profile.origin == ORIGIN and profile.root.parent == Path(gettempdir()).resolve()
            app.state.weekly_examples = weekly_examples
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
        status = client.call(path)
        stage = status["stage"]
        if stage == expected:
            return status
        assert stage not in ("failed", "review"), stage
        sleep(.15)
    raise TimeoutError("Synthetic file")


def denied(client, path, code, sheet=0, **opts):
    for suffix in (
        f"/preview?view=cleaned&sheet={sheet}", f"/cleaned.csv?sheet={sheet}", "/cleaned.xlsx",
        f"/cleaned.tsv?sheet={sheet}", f"/cleaned.json?sheet={sheet}", "/cleaned.json",
        f"/cleaned.xlsx?sheet={sheet}", "/cleaned.tsv.zip", "/cleaned.csv.zip",
    ):
        error = client.call(path + suffix, expected=(code,), **opts)
        if code == 409:
            assert error["detail"] == "changed"


def download_csv(client, path, sheet):
    payload = client.download(f"{path}/cleaned.csv?sheet={sheet}", "text/csv")
    return list(csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True))


def read_book(path):
    names = [name for name, _ in catalog(path)]
    result = []
    for i, _, records in tables(path, list(range(len(names))), lambda *_: None, preserve=True):
        rows = []
        for _, row, formulas in records:
            assert not formulas
            rows.append(row)
        result.append((names[i], rows))
    return result


def download_book(client, path, root, sheet=None):
    # Require the whole workbook to open again with the Studio import reader.
    out = root / "exported.xlsx"
    mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    query = "" if sheet is None else f"?sheet={sheet}"
    out.write_bytes(client.download(path + "/cleaned.xlsx" + query, mime))
    return read_book(out)


def check_formats(client, path, root, expected):
    # The second worksheet is selected, including rows beyond the preview page.
    assert download_book(client, path, root, 1) == [expected[1]]
    data = [dict(name=name, headers=rows[0], rows=rows[1:]) for name, rows in expected]
    for query, content in (("", data), ("?sheet=1", data[1:])):
        raw = client.download(path + "/cleaned.json" + query, "application/json")
        assert json.loads(raw) == {"sheets": content}

    def records(payload, delimiter):
        return list(csv.reader(io.StringIO(payload.decode("utf-8-sig"), newline=""),
                               delimiter=delimiter, strict=True))

    tsv = client.download(path + "/cleaned.tsv?sheet=1", "text/tab-separated-values")
    assert records(tsv, "\t") == expected[1][1]
    for fmt, delimiter in (("csv", ","), ("tsv", "\t")):
        raw = client.download(path + f"/cleaned.{fmt}.zip", "application/zip")
        with ZipFile(io.BytesIO(raw)) as archive:
            assert archive.testzip() is None
            assert len(archive.namelist()) == len(expected)
            for member, (_, values) in zip(archive.namelist(), expected):
                assert member.endswith("." + fmt)
                assert records(archive.read(member), delimiter) == values
    for suffix in (".tsv", ".csv", ".tsv.zip?sheet=1", ".csv.zip?sheet=1",
                   ".json?sheet=64", ".xlsx?sheet=-1"):
        client.call(path + "/cleaned" + suffix, expected=(422,))
    print("Single-sheet and complete Excel, CSV, TSV and JSON exports passed", flush=True)


def decisions(a, b, base, root):
    header = "Date,Quantity,UnitPrice,CustomerID,OrderID,Country,Item".split(",")
    first = "2026-01-05,1,10,A,O1,East,  Tea  ".split(",")
    missing = "2026-01-05,,99,C,O2,East,Water".split(",")
    last = "2026-01-05,1,20,A,O1,East,Coffee".split(",")
    source = [header, first, missing, ["   "], first, last]
    book = root / "review.xlsx"
    workbook(book, [[["Reference only"]], source])
    for fmt, selection, choice, indexes in (
        ("csv", 0, "remove", [2, 6]),
        ("xlsx", 1, "keep", [2, 5, 6]),
    ):
        path = base + "/tables/" + str(uuid4())
        data = book.read_bytes() if fmt == "xlsx" else "\n".join(",".join(row) for row in source).encode()
        a.call(path + "/upload/" + fmt + "?prepare=true", data)
        if fmt == "xlsx":
            ready(b, path, "choose")
            a.call(path + "/select", dict(indexes=[selection]))
        review = ready(b, path, "review")
        denied(b, path, 409, selection)
        raw = path + f"/preview?sheet={selection}"
        before = b.call(raw)["rows"]
        assert before[1] == first and before[3][0] == "   " and before[4] == first
        a.call(path + "/prepare", dict(ticket=review["ticket"], duplicates=choice, incomplete="exclude"))
        state = ready(a, path)
        expected = [[v.strip() for v in source[n - 1]] for n in indexes]
        cleaned = b.call(path + "/preview?view=cleaned")
        assert [s["index"] for s in cleaned["sheets"]] == [selection]
        assert cleaned["sheet"] == selection and cleaned["headers"] == header
        assert cleaned["total_rows"] == state["rows"] == len(expected)
        assert cleaned["source_rows"] == indexes and cleaned["rows"] == expected
        assert download_csv(b, path, selection) == [header, *expected]
        exported, = download_book(b, path, root)
        assert exported[1] == [header, *expected]
        if fmt == "xlsx":
            assert exported[0] == "Facts2"
            assert b.call(path + "/preview?sheet=0")["rows"] == [["Reference only"]]
            for suffix in ("/preview?view=cleaned&sheet=0", "/cleaned.csv?sheet=0", "/cleaned.xlsx?sheet=0",
                           "/cleaned.tsv?sheet=0", "/cleaned.json?sheet=0"):
                b.call(path + suffix, expected=(422,))
        assert b.call(raw)["rows"] == before and b.call(path + "/history")["turns"] == []
    print("Confirmed exclusions, retained duplicates, source rows and selected-sheet exports passed", flush=True)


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
        clean = b.call(path + "/preview?view=cleaned")
        assert [clean["headers"], *clean["rows"]] == download_csv(b, path, 0) == page["rows"]
        denied(other, path, 404)
        denied(b, path, 401, headers={"Cookie": ""})
        denied(b, path, 403, headers={"Origin": "https://another.example"})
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
        denied(b, book, 409)
        original = b.call(book + "/preview?sheet=1&offset=50")
        assert original["rows"][0][:3] == ["2025-05-01", "B", "20"] and len(original["rows"]) == 23
        a.call(book + "/select", dict(indexes=[0, 1]))
        ready(b, book)
        assert b.call(book + "/preview?sheet=1&offset=50")["rows"] == original["rows"]
        last = b.call(book + "/preview?view=cleaned&sheet=1&offset=50")
        expected = read_book(xlsx)
        assert last["source_rows"] == list(range(52, 74)) and last["total_rows"] == 72
        assert last["rows"] == expected[1][1][51:]
        assert download_csv(b, book, 1) == expected[1][1]
        assert download_book(b, book, profile.root) == expected
        check_formats(b, book, profile.root, expected)
        decisions(a, b, base, profile.root)
        print("Full workbook, later pages, download headers and read authorization passed", flush=True)

        archived = a.call(base + "/trash", dict(expected_version=changed["project_version"]))
        assert archived["trashed"] and b.projects() == [archived]
        assert not b.call("/product-api/v2/workspace")["projects"]
        restore = dict(expected_version=archived["project_version"])
        b.call(base + "/rename", dict(restore, name="Cannot edit"), expected=(409,))
        other.call(base + "/restore", restore, expected=(404,))
        for endpoint in [base, base + "/tables", path + "/preview", book + "/preview", path + "/history"]:
            b.call(endpoint, expected=(404,))
        denied(b, book, 404)
        print("Original CSV, workbook pages, archived files and reports passed", flush=True)

    with web(profile):
        c = a.another(email)
        assert c.projects() == [archived]
        restored = c.call(base + "/restore", restore)
        assert not restored["trashed"] and a.projects() == [restored]
        c.call(base + "/trash", old, expected=(409,))
        assert c.call(path + "/preview") == page and c.call(path + "/history")["reply"] == report
        assert c.call(book + "/preview?sheet=1&offset=50")["rows"] == original["rows"]
        assert c.call(path + "/preview?view=cleaned") == clean
        assert download_csv(c, path, 0) == page["rows"]
        assert download_book(c, book, profile.root) == expected
        c.call(book + "/delete", {})
        c.call(book + "/preview", expected=(404,))
        denied(c, book, 404)
        meta = profile.root / "tables" / uid.hex / "meta"
        write(meta, dict(load(meta), until=0))
        b.call(path + "/preview", expected=(404,))
        denied(b, path, 404)
        archived = b.call(base + "/trash", dict(expected_version=restored["project_version"]))
        # Revoke a still-active project too, so Trash alone cannot account for the refusal.
        active = project(a, "Revocation")
        target = "/product-api/v2/projects/" + active + "/tables/" + str(uuid4())
        a.call(target + "/upload/csv?prepare=true", b"Date,Region,Revenue\n2023-01-01,Delta,9\n")
        ready(a, target)
        assert download_csv(b, target, 0) == page["rows"]
        with profile.connections() as conn, conn.transaction():
            conn.execute("""UPDATE product_auth.project_owners SET state='revoked',
                         revoked_at=clock_timestamp(), authorization_version=authorization_version+1
                         WHERE project_id IN (%s, %s)""", (UUID(pid), UUID(active)))
        assert not a.projects()
        denied(b, target, 404)
        a.call(base + "/restore", dict(expected_version=archived["project_version"]), expected=(404,))
        print("Restart, restore, original history, deletion, expiry and revoked owner passed", flush=True)


@contextmanager
def disposable():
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
        yield profile


def main():
    with disposable() as profile:
        exercise(profile)


if __name__ == "__main__":
    main()
