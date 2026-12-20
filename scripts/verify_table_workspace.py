"""Exercise durable mode using only a fresh synthetic profile."""

import time
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4, UUID
from concurrent.futures import ThreadPoolExecutor
from scripts.local_tables import isolated, state
from scripts.verify_tables import running, LocalSession, project, chrome


class Account(LocalSession):
    port = 8846
    origin = "http://127.0.0.1:8846"

    def reopen(self):
        self.cookie = self.csrf = ""
        body = dict(account="owner@example.com", password=self.login_key)
        self.csrf = self.call("/auth-api/login", body)["csrf_token"]


def run():
    with isolated(persistent=True) as profile, TemporaryDirectory() as tmp:
        with running(profile):
            c = Account()
            project_id = project(c, "Synthetic")
            base = "/product-api/v2/projects/" + project_id + "/tables"

            def create(i):
                uid = str(uuid4())
                path = base + "/" + uid
                payload = ("Date,Region,Revenue\n2023-01-01,Delta," + str(i) + "\n").encode()
                for code in (200, 409):
                    c.call(path + "/upload/csv", payload, expected=(code,))
                for _ in range(80):
                    if c.call(path)["stage"] == "ready":
                        break
                    time.sleep(0.2)
                ask = {"text": "Delta revenue"}
                with ThreadPoolExecutor(2) as pool:
                    a, b = list(pool.map(lambda _: c.call(path + "/ask", ask), range(2)))
                assert a == b and a["panels"][0]["value"] == f"{i}.00"
                assert len(c.call(path + "/history")["turns"]) == 1
                return path, a

            x, r = create(9)
            y, s = create(15)
            c.call(y + "/ask", dict(text="more", previous=r["turn"]), expected=(409,))
            c.call(y + "/history?turn=" + r["turn"], expected=(404,))
            assert c.call(x + "/history")["reply"] == r
            print("T2 revisions, replay, concurrency and stale parent OK", flush=True)
        assert state.check_container(profile) == "running"
        state.docker("stop", profile.container)
        with running(profile):
            c.reopen()
            assert len(c.call(base)["ids"]) == 2
            assert c.call(y + "/history")["reply"] == s
            other = Account("reader@example.com")
            other.call(x + "/history", expected=(404,))
            other.call(x + "/delete", {}, expected=(404,))
            c.call(x + "/delete", {})
            c.call(x + "/history", expected=(404,))
            assert c.call(y + "/history")["reply"] == s
            assert not (profile.root / "tables" / UUID(x.split("/")[-1]).hex).exists()
            print("T2 database and web restart, account isolation and deletion OK", flush=True)
            source = Path(tmp) / "events.csv"
            source.write_text("Date,Region,Revenue\n2023-03-01,North,30\n2023-03-01,South,15\n")
            rc, rows = chrome(
                c,
                dict(
                    file=str(source),
                    indexes=[],
                    narrow=False,
                    questions=["North revenue", "South?"],
                    reopen=True,
                ),
            )
            if rc:
                print(
                    "failed",
                    [
                        (r.get("location",r.get("stage")), r.get("category"), r.get("error"), r.get("external"))
                        for r in rows
                    ],
                )
            assert not rc and len(rows) == 3 and rows[-1]["stage"] == "done"
            assert [r["panels"][0]["values"] for r in rows[:-1]] == [["30.00"], ["15.00"]]
            print("T2 durable Chrome reload and historical turn OK", flush=True)


if __name__ == "__main__":
    run()
