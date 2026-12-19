"""D1. Serial disposable journeys, fail closed with an append-only sanitized record."""

import argparse
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from scripts.monthly_diagnostics import diagnostics
from decimal import Decimal
import json
from pathlib import Path
import time
import traceback
from uuid import uuid4

from scripts.region_demo import disposable, STUDIO_ORIGIN
from scripts.verify_history import project
from scripts.verify_monthly_brief import local_server
from scripts.verify_regions import Client, counts, data, PASSWORD


class StudioClient(Client):
    port, origin = 8816, STUDIO_ORIGIN


def database(fmt, steps):
    blocked = set()
    with disposable(lambda u, ctx, n: n not in blocked, retention=True, studio=True) as h, instrumented(h), local_server(h, 8816):
        owner = StudioClient(h)
        pid = project(owner, "Studio")
        root = f"/product-api/v2/projects/{pid}"
        url = root + "/studio"
        rows = data["sample"](0)
        a = owner.upload(pid, rows, fmt).split("/")[-2]
        new = [row.copy() for row in rows]
        next(row for row in new if row[-1] == "2024-01-01" and row[0] == "岭南")[1] = "710.15"
        b = owner.upload(pid, new, fmt).split("/")[-2]
        assert a != b
        steps.append("upload")

        body = dict(id=str(uuid4()), revision=a, question="销售趋势和异常月份")
        item = url + "/" + body["id"]
        call = owner.call
        call(url, body, headers={"X-CSRF-Token": "x"}, expected=(401, 403))
        call(url, dict(body, question="利润趋势"), expected=(422,))
        counts(h, 0)
        first = call(url, body)
        (s,) = first["sources"]
        assert s["regions"] == ["岭南", "西北"] and len(s["receipts"]) == 2
        assert s["months"] == ["2023-11", "2023-12", "2024-01"]
        for line, (name, value, day) in enumerate(rows[1:], 2):
            i, j = s["months"].index(day[:7]), s["regions"].index(name)
            assert s["lines"][i][j] == line and int(s["values"][i][j]) == Decimal(value)*100
        assert first["facts"]["delta"] == "-71500"
        counts(h, 1)
        steps.append("source")
        assert call(url, body) == first
        call(item, dict(action="select", version=1, r=40, m=2), expected=(409,))
        call(item, dict(action="ask", receipts=[], version=1), expected=(422,))
        call(item, dict(action="pin", version=2), expected=(409,))
        assert call(item) == first
        counts(h, 1)
        steps.append("conflict")

        def change(v, action="ask", **kw):
            return call(item, dict(version=v, action=action, **kw))

        heat = change(1, question="热力图")
        assert heat["doc"]["focus"]["kind"] == "heat"
        assert change(2, "select", r=0, m=2)["facts"]["amount"] == "41000"
        moved = change(3, question="上个月呢")
        assert moved["facts"]["amount"] == "113000" and moved["doc"]["focus"]["m"] == 1
        steps.append("focus")
        rank = change(4, question="各地区排名")
        assert rank["doc"]["focus"]["kind"] == "rank"
        refused = change(5, question="库存趋势")
        assert refused["doc"]["focus"] == rank["doc"]["focus"]
        assert refused["doc"]["logs"][-1]["reason"] == "scope"
        steps.append("rank")

        alien = owner.upload(project(owner, "Other"), new, fmt).split("/")[-2]
        for wrong in (a, alien):
            call(item, dict(version=6, action="ask", question="两版对比", peer=wrong),
                 expected=(404, 409, 422))
        assert call(item) == refused
        change(6, "jump", index=0)
        both = change(7, question="对比两个版本", peer=b)
        assert both["facts"]["delta"] == "30015" and both["facts"]["changed"] == [2]
        assert [s["version"] for s in both["sources"]] == [1, 2]
        steps.append("versions")
        pinned = change(8, "pin")
        assert call(url)["ids"] == [body["id"]]
        assert call(item) == pinned and pinned["doc"]["pins"][0]["focus"] == both["doc"]["focus"]
        counts(h, 2)
        steps.append("history")
        other = StudioClient(h, "another@example.com")
        for path in [url, item]:
            other.call(path, expected=(404,))
        blocked.add("岭南")
        call(item, expected=(409, 404))
        blocked.clear()
        assert call(item) == pinned
        with h.connections() as c, c.transaction():
            c.execute("UPDATE product_facade.studio_sessions SET signature='x'")
        call(item, expected=(409,))
        racing = dict(body, id=str(uuid4()))
        call(url, racing)
        race_url = url+"/"+racing["id"]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: call(race_url, dict(action="pin", version=1),
                                                    expected=(200, 409)), range(2)))
        assert sum("doc" in obj for obj in results) == 1 and call(race_url)["doc"]["version"] == 2
        second = call(url, dict(body, id=str(uuid4()), question="两版对比", peer=b))
        call(root+"/retention/"+b, dict(action="expire", confirm_revision=b))
        call(url+"/"+second["doc"]["id"], expected=(404, 409))
        counts(h, 2)
        assert call(url)["ids"] == [racing["id"]]
        call(race_url, dict(action="select", version=2, m=1, r=0))
        selected = call(race_url, dict(action="initial", version=3))
        assert selected["doc"]["pins"][0]["focus"]["m"] == 2 and selected["doc"]["focus"]["m"] == 1
        call(race_url, dict(action="ask", question="热力图", version=4))
        assert call(race_url, dict(action="explore", version=5, m=0, r=-1))["doc"]["cursor"] == 0
        steps.append("denied")


@contextmanager
def instrumented(h):
    h.auth = h.app.state.auth_service
    diagnostics(h)
    try:
        yield
    finally:
        h.doCleanups()
        failures = [event for event in h.events if event.get("http", 200) >= 400
                    or event.get("parse", "ok") != "ok"]
        print("studio diagnostics", json.dumps(failures), flush=True)


def chrome(fmt, steps):
    with disposable(retention=True, studio=True) as h, instrumented(h), local_server(h, 8816), tempfile.TemporaryDirectory() as tmp:
        StudioClient(h)
        run_chrome(fmt, steps, tmp, "studio")
        counts(h, 2)


def chrome_journey(profile, fmt, steps, scenario):
    assert profile.origin == "http://127.0.0.1:8836"
    with tempfile.TemporaryDirectory() as tmp:
        run_chrome(fmt, steps, tmp, "studio-f1", review=scenario=="review")


def run_chrome(fmt, steps, tmp, scenario, review=False):
    files = []
    for i in range(2):
        rows = data["sample"](0)
        for row in rows[1:]:
            row[0] = "West" if row[0] == "岭南" else "East"
            if i and row[0] == "West" and row[2] == "2024-01-01":
                row[1] = "710.15"
        dest = Path(tmp)/str(i)/("trial."+fmt)
        dest.parent.mkdir()
        dest.write_bytes(data["encode"](rows, fmt))
        files.append(str(dest))
    config = dict(review=review, narrow=fmt=="xlsx", files=files, shots=os.environ.get("EAC_D1_SHOTS"))
    result = subprocess.run(["node", "scripts/monthly_brief_browser.cjs", tmp, scenario],
                            text=True, capture_output=True, timeout=345,
                            input=json.dumps(dict(pwd=PASSWORD, studio=config))+"\n")
    for line in result.stdout.splitlines():
        item = json.loads(line)
        if "step" in item:
            steps.append(item["step"])
    if result.returncode:
        print(result.stderr[-180:], flush=True)
        raise RuntimeError("Chrome journey")
    assert steps == ["upload", "insights", "linked", "rounds", "report", "compare", "history", "isolation"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["db","chrome"])
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    passed = 0
    with args.output.open("x") as out:
        for fmt in ("csv", "xlsx"):
            steps = []
            started = time.monotonic()
            error = None
            try:
                (database if args.mode=="db" else chrome)(fmt, steps)
                assert len(steps) == 8 and time.monotonic()-started < 360
            except Exception as exc:
                traceback.print_exc()
                error = type(exc).__name__
            else:
                passed += 8
            result = dict(fmt=fmt, steps=steps, error=error, seconds=round(time.monotonic()-started, 3))
            print(json.dumps(result), file=out, flush=True)
            print(result, flush=True)
    if passed != 16:
        raise SystemExit(1)
