"""Opt-in local scope timing. Both paths must produce byte-identical worker replies.

Generated CSV (1M rows) and XLSX (60k rows in selected sheet #2). Fixed 4,096
products, 4 markets and one repeated record. Verify a single product, then a
different region, against both raw replay and integer reference counts/sums.
Measure once per path. No network, model, user profile or real inputs.
"""
import csv
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, time

from backend.local_tables import preview, routes, scope_index, worker
from scripts.verify_table_brief import workbook
from tests.verify_million_import import build, supervised, validate


def verify(rows, fmt):
    with TemporaryDirectory(prefix="eac-synthetic-scope-") as root:
        folder = Path(root)
        path = folder / ("input." + fmt)
        fixture = folder / "input.csv"
        all_items, chosen, _ = build(fixture, rows)
        if fmt == "xlsx":
            with fixture.open(newline="") as stream:
                workbook(path, [[["Unselected sheet"]], csv.reader(stream)])
            fixture.unlink()
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        print(fmt, rows, "rows", path.stat().st_size, "bytes", flush=True)
        until, owner = time() + 3600, "synthetic-scope"
        selection = [int(fmt == "xlsx")]
        worker.write(folder / "meta", dict(format=fmt, digest=digest, prepare=True, until=until, owner=owner))
        worker.write(folder / "selection", selection)
        review = supervised(folder, "review")
        assert not (folder / scope_index.NAME).exists()
        worker.write(folder / "decision", dict(ticket=review["ticket"], duplicates="remove"))
        ready = supervised(folder, "ready")
        assert ready["rows"] == rows - 1
        report = routes.load(folder / "report")
        validate(report, all_items)
        print("index bytes", (folder / scope_index.NAME).stat().st_size, flush=True)
        plan = dict(sources=report["sources"], excluded=ready["excluded"])
        augmented = dict(plan, replay_digest=report["replay_digest"], replay_owner=owner)
        assert scope_index.lookup(path, digest, until, augmented) is not None
        for query, expected in (({"item": ["include", "P17"]}, {"P17": all_items["P17"]}),
                                ({"group": ["include", "B"]}, chosen)):
            replies = []
            for tag, prep in (("original", plan), ("indexed", augmented)):
                start = monotonic()
                payload = preview.isolated_page(path, digest=digest, until=until, selected=selection, sheet=None,
                                                preparation=prep, restrictions=query)
                print(tag, query, "seconds", round(monotonic() - start, 3), flush=True)
                replies.append(payload)
            assert replies[0] == replies[1]
            result = json.loads(replies[1])
            validate(result, expected)
            count = (len(range(17, rows - 1, 4096)) if "item" in query else
                     sum(1 for i in range(rows - 1) if (i // 7) % 4 == 1))
            assert result["rows"] == count
            print("exact rows", count, flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Requires assertions")
    verify(60_000, "xlsx")
    verify(1_000_000, "csv")
