"""Local product investigation acceptance on a fresh loopback PostgreSQL 17 Studio."""

from base64 import b64decode
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

from scripts import studio_preview as preview
from scripts import verify_studio_sync as sync
from tests.test_studio_live import fixture

PORT = 18855
ORIGIN = f"http://127.0.0.1:{PORT}"
QUESTIONS = (
    "什么产品相对来说最受欢迎？是不是越便宜的产品越卖的好？和季节时间有关系吗？",
    "只看2025年",
    "如果改成利润优先呢？",
    "为什么？",
    "恢复全部数据",
)
UNITS = {"A": 120, "B": 240, "C": 360}
PROFIT = {"A": 4560, "B": 5280, "C": 2160}


def prepare(client, source):
    pid = sync.project(client, "Synthetic product inquiry")
    path = f"/product-api/v2/projects/{pid}/tables/{uuid4()}"
    client.call(path + "/upload/xlsx?prepare=true", source,
                headers={"Content-Type": "application/octet-stream"})
    sync.ready(client, path, "choose")
    client.call(path + "/select", dict(indexes=[0, 1]))
    assert sync.ready(client, path)["rows"] == 144
    return path


def values(panel):
    result = {label: Decimal(value) for label, value, *_ in panel["rows"]}
    assert len(result) == len(panel["rows"]) == panel["groups"]
    return result


def verify_turn(reply, index):
    metric = "units" if index < 2 else "profit"
    count = 2 if index in (0, 4) else 1
    expected = UNITS if metric == "units" else PROFIT
    assert reply["topic"] == "comparison" and "live" not in reply
    focus = reply["focus"]
    assert focus["local"] is True and focus["followup"] == (index > 0)
    assert (focus["metric"], focus["by"], focus["order"]) == (metric, "item", "high")
    if count == 1:
        assert focus["scope"] and all("2025-01" in s and "2025-12" in s for s in focus["scope"])
    else:
        assert focus["scope"] is None
    assert reply["rows"] == sum(s["rows"] for s in reply["sources"]) == 72 * count
    primary = reply["panels"][0]
    assert (primary["metric"], primary["by"]) == (metric, "item")
    assert values(primary) == {k: v * count for k, v in expected.items()}
    leader = max(expected, key=expected.get)
    assert leader in reply["insights"][0][1] and str(expected[leader] * count) in reply["insights"][0][1]
    panels = {(p["metric"], p["by"]): p for p in reply["panels"]}
    if index == 0:
        assert values(panels["real_price", "item"]) == {"A": 45, "B": 36, "C": 27}
        assert values(panels["units", "month"]) == {
            f"{year}-{month:02}": 60 for year in (2024, 2025) for month in range(1, 13)
        }
        notes = " ".join(zh for _, zh in reply["inquiry"])
        assert "3 对" in notes and "因果" in notes and "持平" in notes
    if index == 1:
        # Re-run both checks on the narrower scope. Never reuse the two-year finding.
        notes = " ".join(zh for _, zh in reply["inquiry"])
        assert "3 对" in notes and "两个完整自然年" in notes and "持平" not in notes
        assert ("units", "month") not in panels
    if index == 3:
        # Explain the 720 profit gap on the same 2025 scope by comparing B to A.
        sales, cost = (values(panels[m, "item"]) for m in ("sales", "cost"))
        assert sales["B"] - sales["A"] == 3240 and cost["B"] - cost["A"] == 2520
        assert any("3240" in s and "2520" in s for _, s in reply["insights"])


def verify_export(client, path, reports):
    keys = [r["turn"] for r in reports]
    client.call(path + "/presentation", dict(keys=keys[:-1]), expected=(409,))
    deck = client.call(path + "/presentation", dict(keys=keys))
    with ZipFile(BytesIO(b64decode(deck["payload"], validate=True))) as archive:
        assert archive.testzip() is None
        slides = [n for n in archive.namelist() if n.startswith("ppt/slides/slide") and n.endswith(".xml")]
        assert len(slides) == len(reports)
        for i, (text, report) in enumerate(zip(QUESTIONS, reports, strict=True), 1):
            slide = ElementTree.fromstring(archive.read(f"ppt/slides/slide{i}.xml"))
            labels = [node.text for node in slide.findall(".//{*}t") if node.text]
            assert text in labels and any(report["revision"] in v for v in labels)
            for product, value, *_ in report["panels"][0]["rows"]:
                assert labels[labels.index(product) + 1] == value


def verify_changes(owner, other):
    from backend.local_tables.operating_fixture import workbook

    pid = sync.project(owner, "Synthetic comparison of two weeks")
    path = f"/product-api/v2/projects/{pid}/tables/{uuid4()}"
    owner.call(path+"/upload/xlsx?prepare=true", workbook(), headers={"Content-Type": "application/octet-stream"})
    sync.ready(owner, path, "choose")
    owner.call(path+"/select", dict(indexes=[0]))
    assert sync.ready(owner, path)["rows"] == 28
    inquiry = owner.call(path+"/ask", dict(text="最近生意怎么样，哪些商品拖累了业绩？我该先处理什么？"))
    assert inquiry["focus"]["pulse"] == "fortnight"
    assert values(inquiry["panels"][0]) == {"A": -875, "B": 280}
    profit = owner.call(path+"/ask", dict(text="Prioritize profit", previous=inquiry["turn"]))
    assert profit["panels"][0]["metric"] == "profit" and values(profit["panels"][0]) == {"A": -700, "B": 210}
    branch = owner.call(path+"/ask", dict(text="排除它", previous=inquiry["turn"]))
    assert values(branch["panels"][0]) == {"B": 280} and branch["rows"] == 14
    assert owner.call(path+"/history?turn="+inquiry["turn"])["reply"] == inquiry
    other.call(path+"/history?turn="+inquiry["turn"], expected=(404,))
    print("PASS paired change, profit switch, fresh exclusion and isolated history", flush=True)


def exercise(profile):
    book = profile.root / "products.xlsx"
    fixture(book)
    source = book.read_bytes()
    with sync.web(profile):
        preview.assets()
        owner = sync.Browser(uuid4().hex + "@example.com")
        path = prepare(owner, source)
        reports = []
        for index, question in enumerate(QUESTIONS):
            parent = reports[-1]["turn"] if reports else None
            reply = owner.call(path + "/ask", dict(text=question, previous=parent), expected=(200, 409, 422, 429, 503))
            if "detail" in reply:
                detail = reply["detail"]
                if detail in ("live_context", "live_metric", "live_ambiguous", "changed", "live_filter",
                              "live_fields", "clarify", "live_scope", "preview_busy", "preview_resource", "live_busy"):
                    print("Rejected turn", index + 1, detail, flush=True)
                raise AssertionError("Expected a successful local analysis")
            verify_turn(reply, index)
            reports.append(reply)
            print("PASS turn", index + 1, reply["focus"]["metric"], reply["rows"], "source rows", flush=True)

        # Starting over without a parent must not inherit the last profit objective.
        assert owner.call(path + "/ask", dict(text=QUESTIONS[0])) == reports[0]
        history = [[r["turn"], text] for r, text in zip(reports, QUESTIONS, strict=True)]
        for report in reports:
            saved = owner.call(path + "/history?turn=" + report["turn"])
            assert saved == dict(turns=history, reply=report)
        verify_export(owner, path, reports)
        print("PASS independent restart, signed history and PPTX values", flush=True)

        other = sync.Browser(uuid4().hex + "@example.com")
        duplicate = prepare(other, source)
        key = reports[1]["turn"]
        follow = dict(text=QUESTIONS[2], previous=key)
        other.call(path + "/ask", follow, expected=(404,))
        other.call(path + "/history", expected=(404,))
        other.call(path + "/presentation", dict(keys=[r["turn"] for r in reports]), expected=(404,))
        assert other.call(duplicate + "/ask", follow, expected=(409,))["detail"] == "changed"
        other.call(duplicate + "/history?turn=" + key, expected=(404,))
        assert other.call(duplicate + "/history") == dict(turns=[], reply=None)
        invalid = ("0" if key[0] != "0" else "1") + key[1:]
        assert owner.call(path + "/ask", dict(follow, previous=invalid), expected=(409,))["detail"] == "changed"
        assert owner.call(path + "/history") == dict(turns=history, reply=reports[-1])
        verify_changes(owner, other)
        preview.logout(other)
        preview.logout(owner)
        print("PASS account isolation, identical bytes and invalid turn rejection", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    try:
        preview.probe.check()
        with patch.multiple(sync, PORT=PORT, ORIGIN=ORIGIN), patch.multiple(sync.Browser, port=PORT, origin=ORIGIN):
            sync.state.free(PORT)
            with sync.disposable() as profile:
                preview.database(profile)
                exercise(profile)
    except preview.probe.Blocked as exc:
        print("BLOCKED", exc)
        return 1
    except Exception as exc:
        # Do not print database connection strings, cookies or HTTP response bodies.
        frame = exc.__traceback__
        location = ""
        while frame:
            if Path(frame.tb_frame.f_code.co_filename).name == "verify_product_inquiry.py":
                location = f"line {frame.tb_lineno}"
            frame = frame.tb_next
        print("FAILED", type(exc).__name__, location)
        if (isinstance(exc, AssertionError) and len(exc.args) == 1 and type(exc.args[0]) is tuple
                and exc.args[0] and type(exc.args[0][0]) is int and 400 <= exc.args[0][0] <= 599):
            print("HTTP", exc.args[0][0])
        return 1
    print("PASS synthetic product investigation and disposable PG17 cleanup")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
