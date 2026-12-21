"""SG: isolated bilingual Studio, signed scope changes and actual chart geometry."""
from base64 import b64decode
import csv
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from scripts.verify_region_scope import verify_charts
from scripts.verify_table_amounts import wait
from scripts.verify_table_brief import workbook
from scripts.verify_table_workspace import Account, isolated, running, chrome, project
from tests.test_scope_generalization import NAMES, oracle, pair, sample, selected


def signed_turns(c, url, prompt, local, change, data, names, *, planned=False):
    first = c.call(url+"/ask",dict(text=prompt))
    filtered = c.call(url+"/ask",dict(text=local,previous=first["turn"]))
    assert filtered["sections"][1] == first["sections"][1]
    assert filtered["sections"][0]["report"]["scope"]["group"] == names[0]
    edit = dict(text=change,previous=filtered["turn"])
    updated = c.call(url+"/ask",edit)
    if planned:
        assert filtered["planning"]["policy"] == updated["planning"]["policy"] == "table-scope-v1"
        assert filtered["planning"]["digest"] != updated["planning"]["digest"]
    assert c.call(url+"/ask",edit) == updated
    for s in updated["sections"]:
        assert s["report"]["scope"]["group"] == names[2]
    keys = []
    for reply, rows in ((first,data),(filtered,data),(updated,selected(data,names[2]))):
        keys.append(reply["turn"])
        assert c.call(url+"/history?turn="+keys[-1])["reply"] == reply
        _, n, value = oracle(rows)
        ticket = reply["sections"][1]["report"]["panels"][0]
        assert ticket["value"] == value and ticket["rows"][0][2] == n
    c.call(url+"/ask",dict(text=local,previous=keys[-1]),expected=(422,))
    assert [r[0] for r in c.call(url+"/history")["turns"]] == keys
    c.call(url+"/presentation",{"keys":keys[:-1]},expected=(409,))
    request = {"keys":keys}
    with ZipFile(BytesIO(b64decode(c.call(url+"/presentation",request)["payload"]))) as z:
        xml = b" ".join(z.read(k) for k in z.namelist() if k.startswith("ppt/slides/slide"))
        assert xml.count(b"EVIDENCE GAP")==4 and xml.count(updated["revision"].encode())==6
        assert xml.count(b"OUTLOOK")==1 and xml.count(b"ORDERS")==1
        assert names[2].encode() in xml and oracle(selected(data,names[2]))[2].encode() in xml
    for denied in (Account("outsider@example.com"),c):
        if denied is c:
            c.call(url+"/delete",{})
        denied.call(url+"/ask",edit,expected=(404,))
        denied.call(url+"/history?turn="+keys[-1],expected=(404,))
        denied.call(url+"/presentation",request,expected=(404,))


def run(zh, *, planned=False, spans=False):
    fmt = "xlsx" if zh else "csv"
    data, names = sample(int(zh)), NAMES[int(zh)]
    prompt = "。".join(pair(int(zh)))
    common = "以上均只包含"+names[1]+"地区" if zh else "Restrict all calculations to "+names[1]
    local = "此预测仅使用"+names[0]+"地区" if zh else "Limit the forecast to "+names[0]
    change = "改为两项均只使用"+names[2]+"地区" if zh else "Instead restrict both to "+names[2]
    ambiguous = "本次预测仅使用未知地区" if zh else "Limit the forecast to anUnknownRegion"
    if planned:
        common = ("两项都只算 "+names[1]+" 地区" if zh else
                  "For both of these results, use "+names[1]+" and no other region")
        local = ("此次预测仅纳入"+names[0]+"地区" if zh else
                 "For the forecast, count "+names[0]+" alone")
        change = ("改为两项均只核算"+names[2]+"市场" if zh else
                  "Instead for both tasks, include "+names[2]+" and nothing else")
        ambiguous = ("该预测只算未知地区" if zh else
                     "For the forecast, use anUnknownRegion and no other region")
    if spans:
        assert planned
        common = ("两项都只看"+names[1]+"，其他地区不算" if zh else
                  "Please use "+names[1]+" alone for both calculations")
        local = ("该预测只看"+names[0]+"，其余区域不算" if zh else
                 "Please consider "+names[0]+" alone for the forecast")
        change = ("改为两项都只看"+names[2]+"，其他地区不计入" if zh else
                  "Instead count "+names[2]+" exclusively for both tasks")
        ambiguous = ("该预测只看未知地区，其他地区不计" if zh else
                     "Use anUnknownRegion and no other region for this forecast")
    with TemporaryDirectory() as d, isolated(persistent=True) as profile, running(profile):
        f = Path(d)/("sample."+fmt)
        rows = [["Date","Quantity","UnitPrice (USD)","CustomerID","OrderID","Country","Item"]]
        rows.extend([r[k] for k in ("date","units","price","client","order","group","item")] for r in data)
        if zh:
            workbook(f,[rows])
        else:
            with f.open("w",newline="") as out:
                csv.writer(out).writerows(rows)
        c = Account()
        url = "/product-api/v2/projects/"+project(c,"Test")+"/tables/"+str(uuid4())
        c.call(url+"/upload/"+fmt, f.read_bytes(), headers={"Content-Type":"application/octet-stream"})
        if zh:
            assert wait(c,url,{"choose","failed"})["stage"]=="choose"
            c.call(url+"/select",{"indexes":[0]})
        assert wait(c,url,{"ready","failed"})["stage"]=="ready"
        signed_turns(c,url,prompt,local,change,data,names,planned=planned)
        if spans:
            with profile.connections() as conn:
                ledger = conn.execute("SELECT state,reserved,response FROM table_scope.insight_mock_calls").fetchall()
            # Two accepted changes, one rejected conflict. Repeat reads,
            # duplicate edit, foreign account and deletion do not add calls.
            assert sorted(s for s,_,_ in ledger)==["ready","ready","rejected"]
            assert all(n==24576 and (not p or p["version"]=="scope-spans-v2") for _,n,p in ledger)
        print(fmt,"API three turns, six pages, replay, stale, conflict, isolation and deletion OK",flush=True)

        def browser(questions, count, **options):
            rc, log = chrome(c,dict(file=str(f),indexes=[0] if zh else [],narrow=zh,
                                    questions=questions,slides=True,reopen=True,audit=True,**options))
            if rc:
                print("failed",[(r.get("stage"),r.get("reason"),r.get("echo")) for r in log],flush=True)
            assert not rc and len(log)==len(questions)+1 and log[-1]["stage"]=="done"
            assert log[-1]["slides"]==count
            return log

        full = browser([prompt+"。"+common,"#1 compare backtests","#2 more details"],4)
        keep = selected(data,names[1])
        verify_charts(full,keep,keep,names[1],True)
        specific = browser([prompt+"。"+local],2)
        verify_charts(specific,selected(data,names[0]),data,names[0],False)
        print(fmt,"Chrome global, two drills and forecast-only 4/4 OK",flush=True)
        name = sorted(names)[0]
        recovered = browser([prompt+"。"+ambiguous,"#1 "+name],4,scopeChoice=True)
        assert [o["gaps"] for o in recovered[0]["objectives"]]==[["scope"],[]]
        assert not recovered[0]["objectives"][0]["indices"]
        assert recovered[0]["panels"] == [recovered[1]["panels"][i] for i in recovered[1]["objectives"][1]["indices"]]
        verify_charts(recovered[1:],selected(data,name),data,name,False)
        print(fmt,"Chrome partial and targeted recovery 2/2 OK",flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for small in (False,True):
        run(small)
