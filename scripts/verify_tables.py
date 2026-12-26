"""Fresh local Studio test fixture. No arguments accept deployed profiles or input paths."""

from contextlib import contextmanager
from http.client import HTTPConnection
import json
import multiprocessing
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
import time
from uuid import UUID, uuid4

from scripts.local_tables import isolated, serve
from scripts.studio_restart_checks import Session
from scripts.verify_history import project


@contextmanager
def running(profile):
    proc = multiprocessing.get_context("spawn").Process(target=serve, args=(profile,))
    proc.start()
    try:
        for _ in range(120):
            assert proc.is_alive()
            c = HTTPConnection("127.0.0.1", int(profile.origin.split(":")[-1]), timeout=2)
            try:
                c.request("GET", "/studio/")
                res = c.getresponse()
                assert res.status == 200 and b"local-tables" in res.read()
                break
            except OSError:
                time.sleep(0.2)
            finally:
                c.close()
        else:
            raise TimeoutError("Startup")
        yield proc
    finally:
        if proc.is_alive():
            proc.terminate()
        proc.join(30)
        if proc.is_alive():
            proc.kill()
            proc.join()
            raise TimeoutError("Shutdown")


class LocalSession(Session):
    def __init__(self, account="owner@example.com"):
        self.login_key = secrets.token_urlsafe(24) + "Ab9"
        super().__init__(self, account)

    def registration(self, account):
        return dict(account=account, display_name="Test", password=self.login_key)


def chrome(client, case):
    with TemporaryDirectory() as folder:
        result = subprocess.run(
            ["node", "scripts/monthly_brief_browser.cjs", folder, "local-persistent" if client.port==8846 else "local-tables"],
            text=True,
            capture_output=True,
            timeout=510,
            input=json.dumps(dict(pwd=client.login_key, studio=case)) + "\n",
        )
        reports=[json.loads(line) for line in result.stdout.splitlines()]
        if case.get("slides") and result.returncode==0:
            from scripts.verify_presentation import verify
            pages = []
            for row in reports[:-1]:
                if not row.get("objectives"):
                    pages.append(row)
                    continue
                for item in row["objectives"]:
                    extra = item["checks"]
                    main = [v for v in item["indices"] if v not in extra]
                    if main:
                        pages.append(dict(panels=[row["panels"][v] for v in main]))
                    if item["gaps"]:
                        pages.append(dict(gap=True))
                    if extra:
                        pages.append(dict(panels=[row["panels"][v] for v in extra]))
            verify(Path(folder), pages)
            reports[-1]["slides"] = len(pages)
        return result.returncode,reports


def test_browser():
    with isolated() as profile, running(profile), TemporaryDirectory() as d:
        client = LocalSession()
        source = Path(d) / "events.csv"
        source.write_text(
            "Region,Sales,Date\n"
            + "".join(f"Zone{i%3},{i%7},2024-{i%12+1:02}-01\n" for i in range(6001))
        )
        rc, rows = chrome(
            client,
            dict(
                file=str(source),
                indexes=[],
                narrow=False,
                questions=["Sales trend", "Compare regions", "More details"],
            ),
        )
        if rc:
            print([x.get("stage") for x in rows], flush=True)
        assert not rc and len(rows) == 4 and rows[-1]["stage"] == "done"
        for row in rows[:-1]:
            assert row["width"] and row["rows"] == 6001 and all(x["ok"] for x in row["panels"])
        assert rows[1] == dict(rows[2], question=1)
        assert sum(float(x) for x in rows[0]["panels"][0]["values"]) == sum(i % 7 for i in range(6001))
        print("browser 3/3", flush=True)


def test_api():
    import os
    import signal

    with isolated() as profile:
        with running(profile) as web:
            owner = LocalSession()
            pid = project(owner, "Synthetic")
            root = "/product-api/v2/projects/" + pid + "/tables/"
            uid = str(uuid4())
            path = root + uid

            def submit(blob, name=path, expected=200):
                return owner.call(
                    name + "/upload/csv",
                    blob,
                    headers={"Content-Type": "application/octet-stream"},
                    expected=(expected,),
                )

            def wait_for(stage):
                for _ in range(200):
                    view = owner.call(path)
                    if view["stage"] == stage:
                        return view
                    time.sleep(0.2)
                raise AssertionError(stage)

            raw = b"Date,Sales,Region,Other\n" + b"2025-01-01,5,A,ok\n" * 170000
            folder = profile.root / "tables" / UUID(uid).hex
            assert submit(raw)["id"] == uid
            # Only signal the exact test worker of this disposable server and file.
            for _ in range(70):
                listing = subprocess.run(["/bin/ps", "-axo", "pid,ppid,command"], capture_output=True)
                candidates = []
                for entry in listing.stdout.decode(errors="ignore").splitlines():
                    cols = entry.split(None, 2)
                    if (
                        len(cols) == 3
                        and cols[1] == str(web.pid)
                        and cols[2].endswith(" -B -m backend.local_tables.worker " + str(folder))
                    ):
                        candidates.append(int(cols[0]))
                if candidates:
                    assert len(candidates) == 1 and profile.root.parent == folder.parents[2]
                    os.kill(candidates[0], signal.SIGKILL)
                    break
                time.sleep(0.05)
            else:
                raise AssertionError("owned worker")
            assert wait_for("failed")["reason"] == "interrupted"
            owner.call(path + "/retry", {})
            owner.call(path + "/retry", {}, expected=(409,))
            submit(raw, expected=409)
            other = LocalSession("second@example.com")
            other.call(path, expected=(404,))
            other.call(path + "/ask", {"text": "Sales"}, expected=(404,))
            owner.call(path.replace(pid, project(owner, "Other")), expected=(404,))
            owner.call(
                path + "/ask", {"text": "Sales"}, headers={"X-CSRF-Token": "bad"}, expected=(401, 403)
            )
            assert wait_for("ready")["rows"] == 170000
            report = owner.call(path + "/ask", {"text": "Sales trend"})
            assert report["panels"][0]["rows"][0][1] == "850000.00"
            assert report["rows"] == 170000
            owner.call(path + "/ask", {"text": "profit"}, expected=(422,))
            web.kill()
            web.join(8)
        with running(profile):
            assert owner.call(path + "/ask", {"text": "Sales trend"}) == report
            other.call(path, expected=(404,))
            output = folder / "report"
            before = output.read_bytes()
            output.write_bytes(before + b" ")
            owner.call(path + "/ask", {"text": "Sales trend"}, expected=(409,))
            output.write_bytes(before)
            meta = json.loads((folder / "meta").read_text())
            meta["until"] = time.time() - 1
            (folder / "meta").write_text(json.dumps(meta))
            owner.call(path, expected=(404,))
            owner.call(path + "/ask", {"text": "Sales trend"}, expected=(404,))
            assert uid not in owner.call(root.rstrip("/"))["ids"]
            print("worker interruption, retry, replay, auth, expiry and Web recovery OK", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    test_browser()
    test_api()
