"""Only freshly created loopback profiles may exercise local slide download."""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import time
from scripts.verify_table_workspace import Account, isolated, running, chrome, project


def run():
    with isolated(persistent=True) as profile, running(profile), TemporaryDirectory() as d:
        c = Account()
        f = Path(d) / "orders.csv"
        f.write_text(
            "Date,Quantity,UnitPrice,CustomerID,OrderID,Country,Item\n"
            + "".join(f"{2020+(i+11)//12}-{(i+11)%12+1:02d}-01,1,50,X,A{i},Z,S\n" for i in range(25))
        )
        rc, rows = chrome(
            c,
            dict(
                file=str(f),
                indexes=[],
                narrow=True,
                questions=[
                    "2020-2022 GMV trend and forecast 2023-2025",
                    "Compare backtests",
                    "客户画像与复购",
                    "按订单频次",
                ],
                slides=True,
                audit=True,
            ),
        )
        if rc:
            print("failed", [r.get("stage") for r in rows], flush=True)
        assert not rc and len(rows) == 5 and rows[-1]["slides"] == 4
        assert all(r["width"] and all(p["ok"] for p in r["panels"]) for r in rows[:-1])
        assert all(
            p["values"] == ["50.00"] * 36
            for p in rows[0]["panels"]
            if p["key"].endswith("_gross.future")
        )
        print("T3 projection and presentation 4/4", flush=True)
        pid = project(c, "Own")
        path = "/product-api/v2/projects/" + pid + "/tables/" + str(uuid4())
        c.call(path + "/upload/csv", f.read_bytes())
        for _ in range(90):
            if c.call(path)["stage"] == "ready":
                break
            time.sleep(0.2)
        first = c.call(path + "/ask", dict(text="Sales"))
        keys = dict(keys=[first["turn"]])
        assert c.call(path + "/presentation", keys)["payload"].startswith("UEs")
        c.call(path + "/ask", dict(text="Sales trend"))
        c.call(path + "/presentation", keys, expected=(409,))
        other = Account("second@example.com")
        other.call(path + "/presentation", keys, expected=(404,))
        c.call(path + "/delete", {})
        c.call(path + "/presentation", keys, expected=(404,))
        print("T3 authorized, stale, account, deleted 4/4")


if __name__ == "__main__":
    run()
