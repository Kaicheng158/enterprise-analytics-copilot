"""S1. Verify regional scopes in disposable, persistent Studio profiles."""

from base64 import b64decode
import csv
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from scripts.verify_table_amounts import wait
from scripts.verify_table_brief import workbook
from scripts.verify_table_workspace import Account, isolated, running, chrome, project


from tests.test_scope_contract import GROUPS, HORIZON, ORDER, ZH, TICKET, lines, oracle


def verify_charts(log, history, orders, name, shared):
    paired = log[0]
    monthly, _, _ = oracle(history)
    _, n, value = oracle(orders)
    for turn in log[:-1]:
        assert turn["width"] and turn["sources"]
        assert all(p["ok"] and p["unit"] for p in turn["panels"])
    assert not any(o["gaps"] for o in paired["objectives"])
    assert len(paired["filters"]) == (2 if shared else 1)
    assert all(name in s and str(len(history)) in s for s in paired["filters"])
    assert paired["rows"] == len(orders)
    panels = {p["key"]:p for p in paired["panels"]}
    ticket = panels["basket.population"]
    assert ticket["values"] == [value] and ticket["counts"] == [n]
    for i, metric in enumerate(("gross.month", "returns.month")):
        chart = panels[metric]
        assert chart["labels"] == sorted(monthly)
        assert chart["counts"] == [v[2] for _,v in sorted(monthly.items())]
        assert list(map(Decimal,chart["values"])) == [v[i] for _,v in sorted(monthly.items())]
    if shared:
        assert ticket in log[2]["panels"]
        assert len(log[1]["panels"]) == 6
        assert all(p in paired["panels"] for p in log[1]["panels"])
        assert log[1]["filters"] and log[2]["filters"]


def run(zh):
    fmt = "xlsx" if zh else "csv"
    groups = GROUPS[int(zh)]
    data = lines(groups, int(zh))
    first = [r for r in data if r["group"] != groups[0]]
    last = [r for r in data if r["group"] != groups[2]]
    pair = ZH+"。"+TICKET if zh else HORIZON+". "+ORDER
    exclude = "所有计算都排除"+groups[0] if zh else "Exclude "+groups[0]+" from all calculations"
    local = "仅预测排除"+groups[0] if zh else "For the forecast only, omit "+groups[0]
    change = "改为所有计算排除"+groups[2] if zh else "Instead exclude "+groups[2]+" from all calculations"
    drill = "#1 对比回测" if zh else "#1 compare backtests"
    detail = "#2 展开" if zh else "#2 more details"
    with TemporaryDirectory() as d, isolated(persistent=True) as profile, running(profile):
        c = Account()
        f = Path(d)/("book."+fmt)
        rows = [["Date","Quantity","UnitPrice (USD)","CustomerID","OrderID","Country","Item"]]
        rows.extend([r[k] for k in ("date","units","price","client","order","group","item")] for r in data)
        if zh:
            workbook(f,[rows])
        else:
            with f.open("w", newline="") as out:
                csv.writer(out).writerows(rows)
        url = "/product-api/v2/projects/"+project(c,"Synthetic")+"/tables/"+str(uuid4())
        c.call(url+"/upload/"+fmt, f.read_bytes(), headers={"Content-Type":"application/octet-stream"})
        if zh:
            assert wait(c,url,{"choose","failed"})["stage"] == "choose"
            c.call(url+"/select",{"indexes":[0]})
        assert wait(c,url,{"ready","failed"})["stage"] == "ready"
        base = c.call(url+"/ask",dict(text=pair))
        filtered = c.call(url+"/ask",dict(text=exclude,previous=base["turn"]))
        peek = c.call(url+"/ask",dict(text=drill,previous=filtered["turn"]))
        amend = dict(text=change,previous=peek["turn"])
        updated = c.call(url+"/ask",amend)
        assert updated == c.call(url+"/ask",amend)
        for saved, selection in ((base,data),(filtered,first),(updated,last)):
            ticket = saved["sections"][1]["report"]
            _, n, value = oracle(selection)
            assert ticket["panels"][0]["value"] == value
            if saved is not base:
                assert ticket["scope"]["orders"] == n and ticket["scope"]["rows"] == len(selection)
            assert c.call(url+"/history?turn="+saved["turn"])["reply"] == saved
        assert peek["rows"] == len(first)
        keys = [r["turn"] for r in (base,filtered,peek,updated)]
        c.call(url+"/ask",dict(text=exclude,previous=updated["turn"]),expected=(422,))
        assert [s[0] for s in c.call(url+"/history")["turns"]] == keys
        c.call(url+"/presentation",{"keys":keys[:-1]},expected=(409,))
        request = {"keys":keys}
        payload = c.call(url+"/presentation",request)["payload"]
        with ZipFile(BytesIO(b64decode(payload))) as z:
            deck = b" ".join(z.read(n) for n in z.namelist() if n.startswith("ppt/slides/slide"))
            assert deck.count(b"EVIDENCE GAP") == 5 and deck.count(b"ORDERS") == 1
            assert groups[2].encode() in deck and oracle(last)[2].encode() in deck
            assert deck.count(updated["revision"].encode()) == 7
        stranger = Account("other@example.com")
        for denied in (stranger,c):
            if denied is c:
                c.call(url+"/delete",{})
            denied.call(url+"/presentation",request,expected=(404,))
            denied.call(url+"/ask",amend,expected=(404,))
            denied.call(url+"/history?turn="+updated["turn"],expected=(404,))
        print(fmt,"API revision, drill, replay, conflict, history, revocation and 7 pages OK",flush=True)
        for shared, questions in ((True,[pair+". "+exclude,drill,detail]),(False,[local+". "+pair])):
            rc, log = chrome(c,dict(file=str(f),indexes=[0] if zh else [],narrow=zh,
                                    questions=questions,slides=True,reopen=True,audit=True))
            if rc:
                print("failed",[r.get("stage") for r in log],flush=True)
            assert not rc and len(log)==len(questions)+1 and log[-1]["stage"]=="done"
            assert log[-1]["slides"] == len(questions)+1
            verify_charts(log,first,first if shared else data,groups[0],shared)
            print(fmt,"Chrome",len(questions),"turns, geometry, filter, order count, history and export OK",flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for narrow in (False,True):
        run(narrow)
