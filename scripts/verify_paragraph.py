"""C1 integration checks on fresh, synthetic, dedicated 8846 instances only."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from scripts.verify_table_workspace import Account, isolated, running, chrome, project
from scripts.verify_table_amounts import wait
from tests.test_paragraph import expected, fixture, source


def run(fmt):
    zh = fmt == "xlsx"
    with TemporaryDirectory() as folder, isolated(persistent=True) as profile, running(profile):
        c = Account()
        rows = fixture(83173 if zh else 918)
        path = source(Path(folder)/("input."+fmt), rows, "Revenue (USD)" if zh else "Revenue (US dollars)")
        q = ("请看月度销售额。查某个地区的销售额。再看该地区的月度趋势。另外看实际里程。" if zh else
             "Show monthly revenue. Show revenue for a specific region. Then show its monthly trend. Separately, check the actual driving distance.")
        reply = "西部" if zh else "West"
        root = "/product-api/v2/projects/" + project(c, "Synthetic") + "/tables/"

        def upload():
            url = root + str(uuid4())
            c.call(url+"/upload/"+fmt, path.read_bytes(), headers={"Content-Type":"application/octet-stream"})
            if zh:
                assert wait(c, url, {"choose", "failed"})["stage"] == "choose"
                c.call(url+"/select", {"indexes":[0]})
            assert wait(c, url, {"ready", "failed"})["stage"] == "ready"
            return url

        url, other = upload(), upload()
        base = c.call(url+"/ask", {"text":q})
        assert [s["missing"] for s in base["sections"]] == [[], ["selection"], ["dependency"], ["distance"]]
        parent = {"text":reply, "previous":base["turn"]}
        c.call(other+"/ask", parent, expected=(409,))
        c.call(url+"/ask", dict(parent, text="unknown"), expected=(422,))
        assert len(c.call(url+"/history")["turns"]) == 1
        with ThreadPoolExecutor(2) as pool:
            x, y = pool.map(lambda _: c.call(url+"/ask", parent), range(2))
        assert x == y == c.call(url+"/ask", parent)
        assert len(c.call(url+"/history")["turns"]) == 2
        assert x["sections"][0] == base["sections"][0] and x["sections"][-1] == base["sections"][-1]
        assert [s["missing"] for s in x["sections"]] == [[], [], [], ["distance"]]
        stranger = Account("other@example.com")
        stranger.call(url+"/ask", parent, expected=(404,))
        stranger.call(url+"/history", expected=(404,))
        c.call(url+"/delete", {})
        c.call(url+"/history", expected=(404,))
        c.call(url+"/ask", parent, expected=(404,))
        c.call(url+"/presentation", {"keys":[base["turn"], x["turn"]]}, expected=(404,))
        print(fmt, "api 5/5", flush=True)

        rc, log = chrome(c, dict(file=str(path), indexes=[0] if zh else [], narrow=zh,
                                questions=[q, reply], audit=True, reopen=True, slides=True, selection=True))
        if rc:
            print("failed", [item.get("stage") for item in log], flush=True)
        assert not rc and len(log) == 3 and log[-1]["stage"] == "done" and log[-1]["slides"] == 8
        first, final = log[:2]
        assert [item["gaps"] for item in first["objectives"]] == [[], ["selection"], ["dependency"], ["distance"]]
        assert [item["gaps"] for item in final["objectives"]] == [[], [], [], ["distance"]]
        assert first["panels"] == final["panels"][:1] and len(final["panels"]) == 3
        for row in (first, final):
            assert row["width"] and row["rows"] == len(rows)
            for i, panel in enumerate(row["panels"]):
                assert panel["ok"] and "USD" in panel["unit"] and panel["key"] == "sales.month"
                assert dict(zip(panel["labels"], panel["values"], strict=True)) == expected(rows, "West" if i else None)
        print(fmt, "browser 6/6", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for format_name in ("csv", "xlsx"):
        run(format_name)
