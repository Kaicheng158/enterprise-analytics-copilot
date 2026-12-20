"""B9. Disposable raw-table workspace only. No existing profiles or filenames accepted."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from uuid import uuid4

from scripts.verify_table_workspace import Account, isolated, running, chrome, project
from tests.test_table_amounts import REFUSE, source


def wait(client, path, stages):
    for _ in range(80):
        status = client.call(path)
        if status["stage"] in stages:
            return status
        sleep(0.2)
    raise AssertionError("worker")


def refused(client, path, keys):
    client.call(path + "/ask", {"text": "sales trend"}, expected=(409,))
    client.call(path + "/history", expected=(409,))
    client.call(path + "/presentation", {"keys": keys}, expected=(409,))


def exercise(fmt, temp):
    narrow = fmt == "xlsx"
    file = Path(temp) / ("monthly." + fmt)
    with isolated(persistent=True) as profile, running(profile):
        c = Account()
        root = "/product-api/v2/projects/" + project(c, "Unit checks") + "/tables/"
        label, unit = ("CNY销售额", "CNY") if narrow else ("USDRevenue", "USD")
        for extra in (REFUSE[0], REFUSE[4], REFUSE[7], (label,)):
            uid = uuid4()
            path = root + str(uid)
            raw = source(file, extra).read_bytes()
            c.call(path + "/upload/" + fmt, raw, headers={"Content-Type": "application/octet-stream"})
            if narrow:
                assert wait(c, path, {"choose", "failed"})["stage"] == "choose"
                c.call(path + "/select", {"indexes": [0]})
            status = wait(c, path, {"ready", "failed"})
            folder = profile.root / "tables" / uid.hex
            if extra != (label,):
                assert status["stage"] == "failed" and status["reason"] in {"currency", "ambiguous"}
                refused(c, path, ["unavailable"])
                assert not any((folder / part).exists() for part in ("report", "turns"))
                continue
            assert status["stage"] == "ready"
            report = c.call(path + "/ask", {"text": "sales trend"})
            assert c.call(path + "/history")["reply"] == report
            before = (folder / "turns").read_bytes()
            # Inject a pre-policy state in this disposable fixture only.
            progress = folder / "progress"
            state = json.loads(progress.read_text())
            del state["basis"]
            progress.write_text(json.dumps(state))
            assert c.call(path)["reason"] == "basis"
            refused(c, path, [report["turn"]])
            assert (folder / "turns").read_bytes() == before
        print("B9", fmt, "API 3/3 and stale state 1/1", flush=True)
        rc, rows = chrome(c, dict(
            file=str(file), indexes=[0] if narrow else [], narrow=narrow, audit=True, reopen=True,
            questions=["销售趋势", "展开"] if narrow else ["Sales trend", "More details"]))
        if rc:
            print("stages", [r.get("stage") for r in rows], flush=True)
        assert not rc and len(rows) == 3 and rows[-1]["stage"] == "done"
        for row in rows[:-1]:
            assert row["width"] and row["rows"] == 2 and all(p["ok"] for p in row["panels"])
            monthly, = [p for p in row["panels"] if p["key"] == "sales.month"]
            assert unit in monthly["unit"] and monthly["labels"] == ["2021-03", "2021-04"]
            assert monthly["values"] == ["13.25", "11.50"]
        print("B9", fmt, "Chrome 2/2", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with TemporaryDirectory() as tmp:
        for ext in ("csv", "xlsx"):
            exercise(ext, tmp)
