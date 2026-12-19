"""EN-02 upload boundary. Fresh disposable PostgreSQL fixtures only."""
import argparse
from http.client import HTTPConnection
import json
from pathlib import Path
import time
from unittest.mock import patch
from uuid import uuid4

from backend.datasets.parser import ParseFailure
from scripts.verify_history import project
from scripts.verify_regions import Client, data, disposable, live


def check(fmt, row):
    with disposable(retention=True) as fixture, live(fixture):
        owner = Client(fixture)
        pid = project(owner, "Upload faults")
        base = f"/product-api/v2/projects/{pid}"
        path = base+"/datasets"
        source = data["encode"](data["sample"](0), fmt)
        mime = "text/csv" if fmt == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        headers = {"Content-Type": mime, "X-Dataset-Metadata": fixture.metadata(filename="sales."+fmt)}

        def upload(payload, **kw):
            return owner.call(path, payload, headers=headers, **kw)

        def reject(reply, expected):
            code = reply["detail"]["code"]
            row["codes"].append(code if code in {"product_file_invalid", "product_cross_site",
                "product_validation_unavailable", "product_persistence_parse_unavailable",
                "dataset_validation_required"} else "other")
            assert not owner.call(path)["revisions"] and owner.call(base)["used_bytes"] == 0
            assert "synthetic_private" not in json.dumps(reply)
            if code == expected:
                row["passed"].append(len(row["codes"]))

        reject(upload(b"\0\xff", expected=(422,)), "product_file_invalid")
        for module, reason, expected in (
            ("backend.product_facade.datasets", "worker_failure", "product_validation_unavailable"),
            ("backend.datasets.persistence", "parse_timeout", "product_persistence_parse_unavailable")
        ):
            fault = ParseFailure(reason)
            fault.worker_reason = "synthetic_private"
            with patch(module+".parse_file", side_effect=fault) as injected:
                reply = upload(source, expected=(422, 503))
                injected.assert_called_once()
            reject(reply, expected)
        reject(owner.call(path, source, headers={**headers, "Origin":"http://127.0.0.1:1"},
                          expected=(403,)), "product_cross_site")
        key = str(uuid4())
        # Lose the success body at the HTTP boundary, then explicitly reconcile the same operation.
        client = HTTPConnection("127.0.0.1", owner.port, timeout=20)
        try:
            client.request("POST", path, source, {**headers, "Origin": owner.origin,
                "Cookie": owner.cookie, "X-CSRF-Token": owner.csrf, "Idempotency-Key": key})
            response = client.getresponse()
            assert response.status in (200, 201)
            response.close()
        finally:
            client.close()
        used = owner.call(base)["used_bytes"]
        assert used > 0
        result = upload(source, key=key, expected=(200, 201))
        assert result["reused"]
        upload(data["encode"](data["sample"](1), fmt), key=key, expected=(409,))
        assert len(owner.call(path)["revisions"]) == 1 and owner.call(base)["used_bytes"] == used
        with fixture.connections() as conn:
            assert conn.execute("SELECT count(*) FROM product_facade.write_idempotency "
                                "WHERE operation='dataset_upload'").fetchone() == (1,)
        row["passed"].append(5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    total = 0
    with args.log.open("x") as out:
        for fmt in ("csv","xlsx"):
            row = dict(fmt=fmt, codes=[], passed=[])
            start = time.monotonic()
            try:
                check(fmt, row)
                assert time.monotonic()-start <= 120
            except Exception as error:
                import traceback
                row["error"] = type(error).__name__
                print([(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)])
                if len(row["passed"]) == 5:
                    row["passed"].pop()
            row["seconds"] = round(time.monotonic()-start, 3)
            total += len(row["passed"])
            print(json.dumps(row), file=out, flush=True)
            print(row, flush=True)
    raise SystemExit(int(total != 10))


if __name__ == "__main__":
    main()
