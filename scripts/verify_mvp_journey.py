"""EV-04: ephemeral synthetic same-account table journey, including actual deletion."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from scripts.verify_region_scope import verify_charts
from scripts.verify_table_brief import workbook
from scripts.verify_table_workspace import Account, isolated, running, chrome
from tests.test_scope_generalization import pair, sample, selected, NAMES


def journey(narrow):
    fmt = "xlsx" if narrow else "csv"
    index = int(narrow)
    rows = sample(index)
    name = NAMES[index][0]
    limit = ("两个指标均仅采用"+name+"地区的数据" if narrow else
             "Across both outputs, use solely "+name+" records")
    questions = ["。".join(pair(index)+[limit]),"#1 compare backtests","#2 more details"]
    cells = [["Date","Quantity","UnitPrice (USD)","CustomerID","OrderID","Country","Item"]]
    cells.extend([r[k] for k in ("date","units","price","client","order","group","item")] for r in rows)
    with TemporaryDirectory() as d,isolated(persistent=True) as profile,running(profile):
        path = Path(d)/("contrast."+fmt)
        if narrow:
            workbook(path,[cells])
        else:
            with path.open("w",newline="") as out:
                csv.writer(out).writerows(cells)
        owner = Account()
        code,log = chrome(owner,dict(journey=True,narrow=narrow,questions=questions,
                                    file=str(path),indexes=[0] if narrow else [],audit=True,
                                    reopen=True,slides=True))
        if code:
            print(fmt,"interrupted",[(s.get("stage"),s.get("reason")) for s in log])
        assert not code and len(log)==4
        subset = selected(rows,name)
        verify_charts(log,subset,subset,name,True)
        done = log[-1]
        assert done["stage"]=="done" and done["slides"]==4 and done["removed"] and done["asks"]==3
        root = done["journeyPath"]
        assert root.startswith("/product-api/v2/projects/") and "/tables/" in root
        assert not (profile.root/"tables"/UUID(root.split("/")[-1]).hex).exists()
        owner.reopen()
        stranger = Account("another@example.com")
        for client in (owner,stranger):
            client.call(root+"/history",expected=(404,))
            client.call(root+"/ask",dict(text=questions[0]),expected=(404,))
            client.call(root+"/presentation",dict(keys=["1"*64]),expected=(404,))
        with profile.connections() as conn:
            assert conn.execute("SELECT state FROM table_scope.insight_mock_calls").fetchall()==[("ready",)]
        print(fmt,"three requests, four slides, reopen, erase and post-delete denial OK",flush=True)

        # A missing exclusion is local to the ticket. Exercise the actual
        # browser's history and presentation paths on a new source.
        gap = ("计算客单价时剔除雾岛的订单" if narrow else
               "Leave Arctic Island orders out of the average order value")
        prompt = "。".join(pair(index)+[gap])
        rc,review = chrome(owner,dict(file=str(path),indexes=[0] if narrow else [],narrow=narrow,
                                     questions=[prompt],audit=True,reopen=True,slides=True))
        assert not rc and len(review)==2 and review[-1]["slides"]==2
        visible = review[0]
        assert visible["width"] and [o["gaps"] for o in visible["objectives"]]==[[],["scope"]]
        assert visible["objectives"][0]["indices"] and not visible["objectives"][1]["indices"]
        assert all(p["ok"] and p["unit"] and not p["key"].startswith("basket.")
                   for p in visible["panels"])
        assert sum(p["key"].endswith("_gross.future") for p in visible["panels"])==4
        print(fmt,"missing order exclusion, retained forecast, reopen and two slides OK",flush=True)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for small in (False,True):
        journey(small)
