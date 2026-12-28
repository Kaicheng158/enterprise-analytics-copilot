"""Opt-in synthetic Studio import probe. Run python -B -m tests.verify_million_import.

Freeze: 3,000,000 source rows, 7 columns, 4,096 SKUs, 4 balanced markets,
10,000 clients, distinct purchase invoices, signed reversals, one duplicate.
Require both supervised stages, exact source counts and independently summed
amounts for every SKU, checksum, repeat scope and cleaned last page. Fail
on any timeout, missing RSS sample or worker error. Do not call a model.
"""
from collections import Counter
from decimal import Decimal
from hashlib import file_digest, sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

from backend.local_tables import ranking, routes, worker
from backend.local_tables.preview import isolated_page


def build(path, rows):
    net, chosen, purchases = Counter(), Counter(), 0
    with path.open("w", encoding="utf-8") as stream:
        stream.write("Date,Invoice,CustomerID,Country,Product,Quantity,UnitPrice\n")
        for n in range(rows):
            i = max(0, n - 1)  # second row duplicates the first
            sku = f"P{i % 4096}"
            country = "ABDE"[(i // 7) % 4]
            units = -1 if i % 53 == 1 else (i % 11) + 1
            invoice = ("C" if units < 0 else "") + str(i)
            cents = 100 + (i * 59) % 1301
            stream.write(f"{46023+i%90},{invoice},{i%10000},{country},{sku},{units},{cents//100}.{cents%100:02d}\n")
            if n == 0:
                continue
            purchases += int(units > 0)
            net[sku] += units*cents
            if country == "B":
                chosen[sku] += units*cents
    return net, chosen, purchases


def validate(report, expected):
    panel = next(p for p in ranking.candidate_panels(report) if p["by"] == "item" and p["metric"] == "net")
    assert panel["groups"] == len(expected) == len(panel["rows"])
    assert {r[0]: Decimal(r[1])*100 for r in panel["rows"]} == dict(expected)
    assert Decimal(panel["value"])*100 == sum(expected.values())
    assert panel["rows"][0][0] == min(expected, key=lambda k: (-expected[k], k))
    print("verified", panel["groups"], "SKUs, net", panel["value"], "leader", panel["rows"][0][:2], flush=True)


def supervised(folder, expected):
    peak, sampler = 0, routes.worker_sample

    def sample(*args):
        nonlocal peak
        value = sampler(*args)
        if value:
            peak = max(peak, int(value))
        return value

    worker.write(folder / "progress", {"stage": "queued", "rows": 0})
    started = monotonic()
    with patch.object(routes, "worker_sample", sample):
        routes.process(folder)
    result = routes.load(folder / "progress")
    print("stage", result["stage"], result.get("reason", ""), "elapsed", round(monotonic()-started, 2),
          "peak KiB sampled", peak, flush=True)
    assert result["stage"] == expected and 0 < peak <= 768*1024, result.get("reason")
    return result


def verify(rows=3_000_000):
    if not __debug__:
        raise RuntimeError("Requires assertions")
    with TemporaryDirectory(prefix="eac-synthetic-million-") as root:
        folder = Path(root)
        path = folder / "input.csv"
        net, chosen, purchases = build(path, rows)
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        print(rows, "CSV source rows, bytes", path.stat().st_size, flush=True)
        worker.write(folder / "meta", dict(format="csv", digest=digest, prepare=True))
        worker.write(folder / "selection", [0])
        review = supervised(folder, "review")
        assert not (folder / "report").exists()
        quality = review["quality"]
        assert quality["total"] == rows and quality["duplicates"] == 1 and not quality["missing"]
        worker.write(folder / "decision", dict(ticket=review["ticket"], duplicates="remove"))
        ready = supervised(folder, "ready")
        assert ready["quality"] == quality and ready["rows"] == rows - 1
        raw = (folder / "report").read_bytes()
        assert sha256(raw).hexdigest() == ready["checksum"]
        report = json.loads(raw)
        assert report["rows"] == rows - 1 and report["digest"] == digest
        assert not report["issues"], report["issues"]
        assert sum(v[1] for buckets in report["order_groups"].values() for v in buckets.values()) == purchases
        validate(report, net)
        args = dict(digest=digest, until=0, selected=[0], sheet=0, preparation={
            "sources": report["sources"], "excluded": ready["excluded"]})
        started = monotonic()
        page = json.loads(isolated_page(path, **args, offset=rows-2))
        assert page["source_rows"] == [rows+1] and page["rows"][0][1].lstrip("C") == str(rows-2)
        print("cleaned last page", round(monotonic()-started, 2), flush=True)
        started = monotonic()
        scope = json.loads(isolated_page(path, **args, restrictions={"group": ["include", "B"]}))
        validate(scope, chosen)
        print("scoped replay seconds", round(monotonic()-started, 2), "PASS", flush=True)


if __name__ == "__main__":
    verify()
