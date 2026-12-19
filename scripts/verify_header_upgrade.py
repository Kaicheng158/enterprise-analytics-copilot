"""F2 upgrade probe. Only fresh synthetic P1 fixtures. Never supply an existing profile."""
import json
from pathlib import Path
import sys
from uuid import uuid4

from scripts.studio_restart_checks import Fixtures, Session, Web, counts, data, fresh, project
from scripts.verify_foundation import upload


def column_rows(label, value, role, unit="USD", zh=False):
    key, date = ("订单号", "日期") if zh else ("order_id", "date")
    columns = [dict(name=key, role="order_id", kind="text", required=True),
               dict(name=date, role="date", kind="date", required=True),
               dict(name=label, role=role, kind="money", unit=unit, required=True)]
    return [[key, date, label], ["001", "2024-01-01", value]], columns


def snapshot(profile):
    with profile.connections() as c:
        return c.execute("""SELECT (SELECT count(*) FROM dataset_store.asset_revisions),
                   (SELECT count(*) FROM dataset_store.dataset_revisions),
                   (SELECT count(*) FROM dataset_store.storage_operations),
                   (SELECT count(*) FROM product_facade.write_idempotency),
                   (SELECT count(*) FROM product_facade.studio_sessions),
                   (SELECT sum(used_bytes) FROM dataset_store.projects),
                   (SELECT sum(reserved_bytes) FROM dataset_store.projects)""").fetchone()


def bridge(log):
    def record(**row):
        print(json.dumps(row), file=log, flush=True)
        print(row, flush=True)

    with fresh() as profile:
        web = Web(profile.root)
        try:
            web.start()
            owner = Session(Fixtures)
            pid = project(owner, "Upgrade")
            root = "/product-api/v2/projects/"+pid
            path, studio = root+"/reconciliation", root+"/studio"
            history = []
            for case, left, right, expected in (
                ("unsupported", ("amount_due (AUD)", "10.00"), ("paid (USD)", "9.99"), "-1"),
                ("inverted", ("paid", "9.99"), ("due", "10.00"), "1"),
                ("unknown", ("Invoice value", "10.00"), ("Remittance", "9.99"), "-1"),
            ):
                body = dict(id=str(uuid4()))
                for field, role, pair in (("orders", "due", left), ("settlements", "paid", right)):
                    rows, columns = column_rows(*pair, role)
                    reply = upload(owner, pid, rows, "csv", case+field, columns)
                    body[field] = reply["dataset_revision_id"]
                report = owner.call(path, body)
                assert report["reconciliation"]["delta"] == expected
                history.append((body, report))
                record(stage="old", case=case, published=True, cents=int(expected))
            legacy = owner.upload(pid, data["sample"](0), "csv").split("/")[-2]
            doc = dict(id=str(uuid4()), revision=legacy, question="Sales trend")
            old = owner.call(studio, doc)
            counts(profile, 7)
            before = snapshot(profile)
            web.stop()
            # Resume once the checked-out application's new code is ready to load.
            if input("Temporary Web stopped. Enter verify to check the upgrade.\n") != "verify":
                raise RuntimeError("Interrupted upgrade")
            web.start()
            owner.login()
            ids = owner.call(studio)["ids"]
            for body, _ in history[:2]:
                assert body["id"] not in ids
                owner.call(studio+"/"+body["id"], expected=(404, 409))
                owner.call(path, body, expected=(404, 409))
                owner.call(path, dict(body, id=str(uuid4())), expected=(404, 409))
            record(stage="new", denied=2)
            good, report = history[2]
            assert set(ids) == {doc["id"], good["id"]}
            assert owner.call(studio+"/"+good["id"]) == report
            assert owner.call(studio+"/"+doc["id"]) == old
            assert before == snapshot(profile)
            counts(profile, 7)
            record(stage="new", compatible=2, unchanged=True)
        finally:
            web.stop()


if __name__ == "__main__":
    if not __debug__ or not sys.stdin.isatty():
        raise RuntimeError("Interactive isolated verification required")
    with Path(sys.argv[1]).open("x") as out:
        bridge(out)
