"""End-to-end smart import contract. Only synthetic records in an isolated instance."""

from pathlib import Path
from tempfile import TemporaryDirectory
import time
from uuid import UUID, uuid4

from scripts.verify_history import project
from scripts.verify_table_brief import workbook
from scripts.verify_tables import LocalSession, isolated, running


def verify():
    with isolated() as profile, running(profile), TemporaryDirectory() as d:
        owner = LocalSession()
        pid = project(owner, "Preparation")
        other = LocalSession("elsewhere@example.com")
        base = f"/product-api/v2/projects/{pid}/tables/"
        header = "Date,Quantity,UnitPrice,CustomerID,OrderID,Country,Item"
        a = "2026-01-05,1,10,A,O1,East,Tea"
        b = "2026-01-05,1,20,A,O1,East,Coffee"
        bad = "2026-01-05,,99,C,O2,East,Water"
        data = "\n".join([header, a, b, a, bad, "   ", ""]).encode()

        def wait(path, target):
            for _ in range(150):
                view = owner.call(path)
                if view["stage"] == target:
                    return view
                assert view["stage"] in ("queued", "index", "profiling", "scan", "summarize"), view["stage"]
                time.sleep(.2)
            raise AssertionError(target)

        def upload(blob=data, fmt="csv"):
            path = base + str(uuid4())
            owner.call(path + "/upload/" + fmt + "?prepare=true", blob,
                       headers={"Content-Type": "application/octet-stream"})
            return path

        def folder(path):
            return profile.root / "tables" / UUID(path.split("/")[-1]).hex

        path = upload()
        state = wait(path, "review")
        q = state["quality"]
        assert [q[k] for k in ("total", "duplicates", "incomplete", "blanks")] == [4, 1, 1, 1]
        question = {"text": "Calculate average order value"}
        owner.call(path + "/ask", question, expected=(409,))
        decision = dict(ticket=state["ticket"], duplicates="remove", incomplete="exclude")
        other.call(path + "/prepare", decision, expected=(404,))
        owner.call(path + "/prepare", decision, headers={"X-CSRF-Token": "invalid"}, expected=(401,403))
        for change in [dict(duplicates=None), dict(incomplete=None), dict(incomplete="fill"),
                       dict(duplicates="yes"), dict(rows=[2])]:
            owner.call(path + "/prepare", dict(decision, **change), expected=(422,))
        second = upload()
        keep = wait(second, "review")
        owner.call(second + "/prepare", decision, expected=(409,))
        for revision, answer, rows, amount in [
            (path, decision, 2, "30.00"),
            (second, dict(decision, ticket=keep["ticket"], duplicates="keep"), 3, "40.00")
        ]:
            owner.call(revision + "/prepare", answer)
            owner.call(revision + "/prepare", answer, expected=(409,))
            ready = wait(revision, "ready")
            assert ready["rows"] == rows and (folder(revision) / "input.csv").read_bytes() == data
            report = owner.call(revision + "/ask", question)
            panel = next(p for p in report["panels"] if p["metric"] == "basket" and p["by"] == "population")
            assert panel["rows"][0][1:3] == [amount, 1]
            assert owner.call(revision + "/history")["reply"]["turn"] == report["turn"]
        mismatch = upload()
        review = wait(mismatch, "review")
        (folder(mismatch) / "input.csv").write_bytes(data + b"\n")
        owner.call(mismatch + "/prepare", dict(decision, ticket=review["ticket"]))
        assert wait(mismatch, "failed")["reason"] == "changed"
        source = Path(d) / "synthetic.xlsx"
        table = [line.split(",") for line in [header, a, b]]
        workbook(source, [table, table, [["Notes"]]])
        path = upload(source.read_bytes(), "xlsx")
        view = wait(path, "choose")
        assert [v["kind"] for v in view["suggestions"]] == ["ambiguous", "ambiguous", "reference"]
        owner.call(path + "/select", {"indexes": [1, 1]}, expected=(422,))
        owner.call(path + "/select", {"indexes": [0, 1]}, expected=(422,))
        owner.call(path + "/select", {"indexes": [1]})
        ready = wait(path, "ready")
        assert ready["rows"] == 2 and ready["selected"] == ["Facts2"]
        print("Smart import: choices, isolation, replay, source integrity, history and sheet scope passed")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    verify()
