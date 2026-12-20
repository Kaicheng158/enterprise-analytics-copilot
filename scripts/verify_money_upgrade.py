"""Exercise an in-place policy upgrade only on a freshly provisioned 8836 fixture."""

import json
from pathlib import Path
import sys
from uuid import uuid4

from scripts.studio_restart_checks import Fixtures, Session, Web, counts, fresh, project
from scripts.verify_foundation import upload
from scripts.verify_header_upgrade import column_rows, snapshot
from scripts.verify_monthly_brief import observe


def bridge(log):
    def record(**event):
        print(json.dumps(event), file=log, flush=True)
        print(event, flush=True)

    with fresh() as profile:
        web = Web(profile.root)
        history = []
        try:
            web.start()
            owner = Session(Fixtures)
            for fmt in ("csv", "xlsx"):
                pid = project(owner, "Isolation " + fmt)
                root = "/product-api/v2/projects/" + pid
                for case, header in (("scale", "Amount Due (USD thousands)"),
                                     ("prefix", "AUDAmountDue"),
                                     ("role", "已支付金额"),
                                     ("control", "USDAmountDue")):
                    body = dict(id=str(uuid4()))
                    for field, role, name, amount in (
                        ("orders", "due", header, "10.00"),
                        ("settlements", "paid", "USDAmountPaid", "9.99"),
                    ):
                        rows, cols = column_rows(name, amount, role)
                        # Identical content can share a receipt. Isolate each pair's business key.
                        rows[1][0] = fmt + case
                        item = upload(owner, pid, rows, fmt, case + field, cols)
                        body[field] = item["dataset_revision_id"]
                    report = owner.call(root + "/reconciliation", body)
                    assert report["reconciliation"]["delta"] == "-1"
                    history.append((fmt, root, case, body, report))
                    record(stage="old", fmt=fmt, case=case, published=True)
            counts(profile, 16)
            before = snapshot(profile), observe(profile)
            web.stop()
            if input("Temporary Web stopped. Enter verify after installing the new policy.\n") != "verify":
                raise RuntimeError("Interrupted")
            web.start()
            owner.login()
            for fmt, root, case, body, old in history:
                studio = root + "/studio"
                path = root + "/reconciliation"
                item = studio + "/" + body["id"]
                ids = owner.call(studio)["ids"]
                if case == "control":
                    assert ids == [body["id"]]
                    assert owner.call(item) == old == owner.call(path, body)
                else:
                    assert body["id"] not in ids
                    owner.call(item, expected=(404, 409))
                    owner.call(path, body, expected=(404, 409))
                    owner.call(path, dict(body, id=str(uuid4())), expected=(404, 409))
                assert before == (snapshot(profile), observe(profile))
                record(stage="new", fmt=fmt, case=case, readable=case == "control", unchanged=True)
        finally:
            web.stop()


if __name__ == "__main__":
    if not __debug__ or not sys.stdin.isatty():
        raise RuntimeError("Interactive isolated verification required")
    with Path(sys.argv[1]).open("x") as out:
        bridge(out)
