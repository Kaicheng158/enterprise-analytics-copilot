"""C3. Exercise actual history, concurrent resolution and multi-turn recovery on fresh profiles."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from scripts.verify_table_workspace import Account, isolated, running, chrome, project
from scripts.verify_table_amounts import wait
from tests.test_equivalence import DEEP, SECOND_SEED
from tests.test_paragraph import expected, fixture, source


def run(zh):
    fmt = "xlsx" if zh else "csv"
    text = DEEP[int(zh)] if zh else DEEP[0].replace(". ", "\n").rstrip(".")
    questions = [text, "#1 more details", "#2 选西部" if zh else "#2 I meant West",
                 "#4 2024年" if zh else "#4 2024", "#3 展开", "East", "2023", "#4 more details"]
    with TemporaryDirectory() as directory, isolated(persistent=True) as profile, running(profile):
        c = Account()
        rows = fixture(SECOND_SEED+10+int(zh))
        path = source(Path(directory)/("ledger."+fmt), rows, "Revenue (USD)" if zh else "Revenue (US dollars)")
        base = "/product-api/v2/projects/" + project(c,"Synthetic") + "/tables/"

        def upload():
            url = base+str(uuid4())
            c.call(url+"/upload/"+fmt, path.read_bytes(), headers={"Content-Type":"application/octet-stream"})
            if zh:
                assert wait(c, url, {"choose","failed"})["stage"] == "choose"
                c.call(url+"/select", {"indexes":[0]})
            assert wait(c, url, {"ready","failed"})["stage"] == "ready"
            return url

        url, other = upload(), upload()
        nested = c.call(other+"/ask", {"text":"Revenue in a specific year for a specific region. Then its monthly trend."})
        second = c.call(other+"/ask", {"text":"2023","previous":nested["turn"]})
        assert second["sections"][0]["bound"] == {"year":"2023"}
        final = c.call(other+"/ask", {"text":"West","previous":second["turn"]})
        for item in final["sections"]:
            panel = item["report"]["panels"][0]
            assert {r[0]:r[1] for r in panel["rows"]} == expected(rows,"West","2023")
        start = c.call(url+"/ask", {"text":questions[0]})
        peek = c.call(url+"/ask", {"text":questions[1], "previous":start["turn"]})
        resume = dict(text=questions[2], previous=peek["turn"])
        for q in ("#2 West excluding returns", "#4 West", "#2 Unknown"):
            c.call(url+"/ask", dict(resume,text=q), expected=(422,))
        assert len(c.call(url+"/history")["turns"]) == 2
        c.call(other+"/ask",resume,expected=(409,))
        stranger = Account("other@example.com")
        stranger.call(url+"/ask",resume,expected=(404,))
        with ThreadPoolExecutor(2) as pool:
            a,b = pool.map(lambda _: c.call(url+"/ask", resume), range(2))
        assert a == b == c.call(url+"/ask",resume)
        assert a["sections"][0] == start["sections"][0]
        assert a["sections"][3] == start["sections"][3]
        assert [s["missing"] for s in a["sections"]] == [[],[],[],["selection"]]
        alt = c.call(url+"/ask",dict(resume,text="#2 East"))
        assert alt["sections"][1]["report"]["context"]["group"] == "East"
        first = c.call(url+"/ask",dict(text=questions[3],previous=a["turn"]))
        assert first["sections"][:3] == a["sections"][:3]
        assert len(c.call(url+"/history")["turns"]) == 5
        # Tamper only with the synthetic root. The child signature is still valid.
        ledger = profile.root/"tables"/url.split("/")[-1].replace("-","")/"turns"
        state = json.loads(ledger.read_text())
        state[start["turn"]]["text"] = "changed"
        ledger.write_text(json.dumps(state))
        c.call(url+"/ask",resume,expected=(409,))
        c.call(url+"/history",expected=(409,))
        c.call(url+"/delete",{})
        c.call(url+"/ask",resume,expected=(404,))
        c.call(url+"/history",expected=(404,))
        print(fmt, "API invalid replies, isolation, replay, branch, integrity, deletion 6/6",flush=True)

        rc, log = chrome(c,dict(file=str(path),indexes=[0] if zh else [],narrow=zh,
                                questions=questions,reopen=True,audit=True,slides=True))
        if rc:
            print("failed", [item.get("stage") for item in log],flush=True)
        assert not rc and len(log)==9 and log[-1]["stage"]=="done" and log[-1]["slides"]==17
        all_months=expected(rows)
        west=expected(rows,"West")
        planned=[[all_months],[all_months],[all_months,west,west],
                 [all_months,west,west,expected(rows,year="2024")],
                 [west],[expected(rows,"East")],[expected(rows,"East","2023")],[expected(rows,year="2024")]]
        for index, (row,values) in enumerate(zip(log[:-1],planned,strict=True)):
            assert row["width"] and row["rows"]==len(rows)
            if index in (0,2,3):
                assert [o["gaps"] for o in row["objectives"]] == {
                    0:[[],["selection"],["dependency"],["selection"]],
                    2:[[],[],[],["selection"]],3:[[],[],[],[]]}[index]
            for panel,points in zip(row["panels"],values,strict=True):
                assert panel["ok"] and "USD" in panel["unit"] and panel["key"]=="sales.month"
                assert dict(zip(panel["labels"],panel["values"],strict=True)) == points
        print(fmt,"Chrome 8/8, reload, reopen and 17 slides",flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    for narrow in (False,True):
        run(narrow)
