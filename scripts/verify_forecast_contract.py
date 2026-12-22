"""C4. Exercise constraint changes in disposable, persistent Studio profiles."""

from base64 import b64decode
import csv
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from scripts.verify_table_amounts import wait
from scripts.verify_table_brief import workbook
from scripts.verify_table_workspace import Account, isolated, running, chrome, project


def run(zh, *, coverage=False):
    fmt = "xlsx" if zh else "csv"
    start = "Forecast GMV for 2023-2024"
    policy = "此预测必须使用五种监督学习模型" if zh else "Use Prophet for this forecast"
    question = ". ".join([start, policy, "Calculate average order value."])
    change = "#1 改为使用三种监督学习模型" if zh else "#1 Instead use three supervised models"
    drill = "#1 对比回测" if zh else "#1 compare backtests"
    valid = start+". Calculate average order value."
    if coverage:
        if zh:
            start = "预测2023年至2024年的GMV"
            policy = "唯一允许的方法是Holt-Winters"
            valid = start+"。计算平均订单金额。"
            question = start+"。"+policy+"。计算平均订单金额。"
        else:
            policy = "The sole permitted technique is CatBoost"
            question = start+". "+policy+". Calculate average order value."
    with TemporaryDirectory() as d, isolated(persistent=True) as profile, running(profile):
        c = Account()
        f = Path(d)/("book."+fmt)
        rows = [["Date","Quantity","UnitPrice","CustomerID","OrderID","Country","Item"]]
        for i in range(36):
            rows.append([f"{2020+i//12}-{1+i%12:02d}-01",2,19,"Buyer",f"Order{i}","Bay","A"])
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
        first = c.call(url+"/ask",dict(text=valid))
        if coverage:
            forecast, ticket = first["sections"]
            assert forecast["report"]["forecast"] == [2023,2024]
            assert ticket["report"]["panels"][0]["value"] == "38.00"
        keys = [first["turn"]]
        peek = c.call(url+"/ask",dict(text=drill,previous=keys[-1]))
        keys.append(peek["turn"])
        amend = dict(text=policy,previous=keys[-1])
        updated = c.call(url+"/ask",amend)
        assert updated == c.call(url+"/ask",amend)
        assert updated["sections"][1] == first["sections"][1]
        assert updated["sections"][0]["missing"] == ["method"]
        c.call(url+"/presentation",{"keys":keys},expected=(409,))
        keys.append(updated["turn"])
        c.call(url+"/ask",dict(text=drill,previous=keys[-1]),expected=(422,))
        assert [s[0] for s in c.call(url+"/history")["turns"]] == keys
        assert c.call(url+"/history?turn="+keys[0])["reply"]["sections"] == first["sections"]
        request = {"keys":keys}
        payload = c.call(url+"/presentation",request)["payload"]
        with ZipFile(BytesIO(b64decode(payload))) as z:
            deck = b" ".join(z.read(n) for n in z.namelist() if n.startswith("ppt/slides/slide"))
            assert b"OUTLOOK" not in deck and deck.count(b"EVIDENCE GAP") == 3
            assert deck.count(b"ORDERS") == 2 and b"38.00" in deck and b"Cannot meet method" in deck
            assert deck.count(updated["revision"].encode()) == 5
        if coverage:
            # Negative and restrictive forms must also survive a signed
            # round trip when they occur inside the objective itself.
            tests = [
                ("不要"+valid if zh else "Do not "+valid.lower(), "cancelled"),
                (start+"，仅使用DeltaK。计算平均订单金额。" if zh else
                 start+" using only DeltaK. Calculate average order value.", "method"),
                (start+"。唯一允许的方法是CatBoost。计算平均订单金额。" if zh else
                 start+". The sole permitted technique is Holt-Winters. Calculate average order value.", "method"),
            ]
            for query, reason in tests:
                saved = c.call(url+"/ask",dict(text=query))
                assert saved["sections"][0]["missing"] == [reason]
                assert saved["sections"][0]["report"] is None
                assert saved["sections"][1]["report"] == first["sections"][1]["report"]
                keys.append(saved["turn"])
                assert c.call(url+"/history?turn="+keys[-1])["reply"] == saved
            with ZipFile(BytesIO(b64decode(c.call(url+"/presentation",request)["payload"]))) as z:
                deck = b" ".join(z.read(n) for n in z.namelist() if n.startswith("ppt/slides/slide"))
                assert b"OUTLOOK" not in deck and deck.count(b"EVIDENCE GAP")==6
                assert deck.count(b"ORDERS")==5 and deck.count(b"Forecast cancelled")==1
            print(fmt,"API three additional restrictions and eleven slides OK",flush=True)
        stranger = Account("other@example.com")
        stranger.call(url+"/presentation",request,expected=(404,))
        c.call(url+"/delete",{})
        c.call(url+"/presentation",request,expected=(404,))
        c.call(url+"/ask",amend,expected=(404,))
        print(fmt,"API correction, masking, history, replay, revocation OK",flush=True)
        rc, log = chrome(c,dict(file=str(f),indexes=[0] if zh else [],narrow=zh,
                                questions=[question,change,drill],slides=True,reopen=True,audit=True))
        if rc:
            print("failed",[r.get("stage") for r in log],flush=True)
        assert not rc and len(log)==4 and log[-1]["stage"]=="done" and log[-1]["slides"]==5
        gap, fixed, backtest = log[:3]
        for r in log[:3]:
            assert r["width"] and r["rows"]==36 and r["sources"] and r["sources"][0]["fields"]
            assert all(s["fields"] == {"date":1,"units":2,"price":3,"client":4,
                                       "order":5,"group":6,"item":7} for s in r["sources"])
            assert all(p["ok"] and p["unit"] for p in r["panels"])
        assert [s["gaps"] for s in gap["objectives"]] == [["method"],[]]
        assert not gap["objectives"][0]["indices"] and not any(s["gaps"] for s in fixed["objectives"])
        original = gap["panels"]
        assert original == [fixed["panels"][i] for i in fixed["objectives"][1]["indices"]]
        assert original[0]["key"]=="basket.population" and original[0]["values"]==["38.00"]
        paths = [p for p in fixed["panels"] if p["key"].endswith("_gross.future")]
        assert len(paths)==4 and all(p["values"]==["38.00"]*24 for p in paths)
        assert len(backtest["panels"])==6 and all(p in fixed["panels"] for p in backtest["panels"])
        print(fmt,"Chrome partial, correction, drill, reopen, five slides OK",flush=True)
        if coverage:
            rc, positive = chrome(c,dict(file=str(f),indexes=[0] if zh else [],narrow=zh,
                                         questions=[valid,drill],slides=True,reopen=True,audit=True))
            if rc or len(positive)!=3:
                print(fmt,"positive exit",rc,len(positive),
                      [(x.get("failure"),x.get("stage")) for x in positive],flush=True)
            assert not rc and len(positive)==3 and positive[-1]["slides"]==3
            paired, errors = positive[:2]
            assert not any(o["gaps"] for o in paired["objectives"])
            assert all(r["width"] and all(p["ok"] for p in r["panels"]) for r in (paired,errors))
            assert len(errors["panels"])==6
            assert all(p in paired["panels"] for p in errors["panels"])
            assert [p["values"] for p in paired["panels"] if p["key"]=="basket.population"]==[["38.00"]]
            assert sum(p["key"].endswith(".future") for p in paired["panels"])==12
            print(fmt,"Chrome independent positive and backtests, three slides OK",flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for narrow in (False,True):
        run(narrow)
