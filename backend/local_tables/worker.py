"""Isolated import process. No credentials, network clients or user code."""

import hashlib
import json
import os
from pathlib import Path
import resource
import signal
import sys

from .engine import DateMeasure, analyze
from .reader import Stop, catalog, check


# Older reports can include Excel date serials as costs or quantities.
BASIS = "amount-v6"


def write(path, data):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def run(folder):
    meta = json.loads((folder / "meta").read_text())
    path = folder / ("input." + meta["format"])

    def update(stage, rows):
        write(folder / "progress", dict(stage=stage, rows=rows))

    with path.open("rb") as source:
        check(hashlib.file_digest(source, "sha256").hexdigest() == meta["digest"], "changed")
    selected = folder / "selection"
    prepare = meta.get("prepare", False)
    if not selected.exists():
        sheets = catalog(path)
        choices = dict(stage="choose", sheets=[s[0] for s in sheets])
        if prepare:
            from .discovery import discover

            choices["suggestions"] = discover(path, sheets)
        if prepare and len(sheets) == 1 and choices["suggestions"][0]["kind"] == "recommended":
            write(selected, [0])
        else:
            write(folder / "progress", choices)
            return
    indexes = json.loads(selected.read_text())
    summary = {}
    row_filter = None
    blocked = False
    if prepare:
        from .quality import filtered, scan

        update("profiling", 0)
        quality = scan(path, indexes, lambda _, count: update("profiling", count))
        catalog_rows = catalog(path)
        summary = dict(quality=quality, selected=[catalog_rows[i][0] for i in indexes])
        options = set()
        if quality["incomplete"] or quality["duplicates"]:
            # Bind a decision to this exact upload, chosen sheets and rescan.
            payload = [folder.name, meta["digest"], indexes, quality, "preparation-v1"]
            ticket = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            decision = folder / "decision"
            if not decision.is_file():
                write(folder / "progress", dict(stage="review", ticket=ticket, **summary))
                return
            answer = json.loads(decision.read_text())
            check(answer["ticket"] == ticket, "changed")
            if quality["incomplete"]:
                check(answer["incomplete"] == "exclude", "selection")
                options.add("incomplete")
            if quality["duplicates"]:
                check(answer["duplicates"] in ("keep", "remove"), "selection")
                if answer["duplicates"] == "remove":
                    options.add("duplicates")
        summary["excluded"] = sorted(options)
        blocked = quality.get("orderFeeConflict", False)

        def row_filter(rows, index):
            return filtered(rows, index, options)

    result = analyze(path, indexes, update, row_filter=row_filter, withhold_order_fees=blocked)
    if prepare:
        check(result["rows"] == quality["total"] - sum(quality[k] for k in options), "changed")
        # Keep the source selection and counts in the checksummed evidence.
        result["preparation"] = dict(quality=quality, excluded=summary["excluded"])
        summary["issues"] = dict(result["issues"])
    result["basis"] = BASIS
    result["digest"] = meta["digest"]
    write(folder / "report", result)
    with (folder / "report").open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    write(folder / "progress", dict(stage="ready", rows=result["rows"],
                                    checksum=checksum, basis=BASIS, **summary))


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (200, 200))
    resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024**2, 8 * 1024**2))
    signal.alarm(240)
    os.umask(0o077)
    folder = Path(sys.argv[1])
    try:
        run(folder)
    except DateMeasure as exc:
        write(folder / "progress", dict(stage="failed", reason=exc.args[0], sheet=exc.sheet, cell=exc.cell))
    except Stop as exc:
        write(folder / "progress", dict(stage="failed", reason=exc.args[0]))
    except Exception:
        write(folder / "progress", dict(stage="failed", reason="format"))
