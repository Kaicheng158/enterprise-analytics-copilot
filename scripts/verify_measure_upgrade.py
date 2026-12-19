"""V0. Reproduce a historical amount misbinding in an isolated synthetic fixture only."""
from pathlib import Path
from uuid import uuid4
import json
import sys

from scripts.studio_restart_checks import Fixtures, Session, Web, counts, fresh, project
from scripts.verify_foundation import upload
from scripts.verify_header_upgrade import snapshot


def sample(name):
    rows = [["Date", name], ["2024-01-01", "4.00"], ["2024-02-01", "5.00"]]
    columns = [dict(name="Date", role="date", required=True, kind="date"),
               dict(name=name, role="revenue", required=True, kind="money", unit="USD")]
    return rows, columns


def check(profile, log):
    web = Web(profile.root)
    try:
        web.start()
        client = Session(Fixtures)
        pid = project(client, "Measures")
        path = "/product-api/v2/projects/"+pid+"/studio"
        history = []
        for i, name in enumerate(("Operating Cost (USD)", "Sales Quantity", "Sales", "Ledger value")):
            rows, cols = sample(name)
            ref = upload(client, pid, rows, "csv", "Source"+str(i), cols)["dataset_revision_id"]
            req = dict(id=str(uuid4()), revision=ref, question="Sales trend")
            doc = client.call(path, req)
            assert doc["sources"][0]["totals"] == ["400", "500"]
            history.append((req, doc))
        counts(profile, 4)
        before = snapshot(profile)
        print(json.dumps(dict(stage="old", wrong=2, controls=2)), file=log, flush=True)
        web.stop()
        if input("Temporary Web stopped. Enter verify after the change.\n") != "verify":
            raise RuntimeError("Interrupted")
        web.start()
        client.login()
        assert set(client.call(path)["ids"]) == {req["id"] for req, _ in history[2:]}
        for req, _ in history[:2]:
            client.call(path+"/"+req["id"], expected=(404, 409))
            client.call(path, req, expected=(404, 409))
            client.call(path, dict(req, id=str(uuid4())), expected=(404, 409))
        for req, original in history[2:]:
            assert client.call(path+"/"+req["id"]) == original
        assert before == snapshot(profile)
        counts(profile, 4)
        print(json.dumps(dict(stage="new", denied=2, controls=2, unchanged=True)), file=log)
    finally:
        web.stop()


if __name__ == "__main__":
    if not __debug__ or not sys.stdin.isatty():
        raise RuntimeError("Interactive isolated verification required")
    with Path(sys.argv[1]).open("x") as handle, fresh() as instance:
        check(instance, handle)
