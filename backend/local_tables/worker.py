"""Isolated import process. No credentials, network clients or user code."""

import errno
import hashlib
import json
import math
import os
from pathlib import Path
import resource
import signal
import sys
import time

from .engine import DateMeasure, analyze
from .reader import MAX_ROWS, Stop, catalog, check, work_units


# Older reports can include Excel date serials as costs or quantities.
BASIS = "amount-v6"


def write(path, data):
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


class ImportClock:
    """Raise only the soft deadline after the parser proves actual progress."""

    def __init__(self, folder):
        self.start = time.monotonic()
        self.hard = 200 * (work_units(MAX_ROWS) if (folder / "input.csv").is_file() else 1)
        self.units = 0
        self.advance(0)

    def advance(self, rows):
        units = work_units(rows)
        if self.units < units <= self.hard // 200:
            remaining = 240 * units - (time.monotonic() - self.start)
            check(remaining > 0, "import_timeout")
            resource.setrlimit(resource.RLIMIT_CPU, (200 * units, self.hard))
            signal.alarm(math.ceil(remaining))
            self.units = units


def run(folder, *, clock=None):
    meta = json.loads((folder / "meta").read_text())
    path = folder / ("input." + meta["format"])

    def update(stage, rows):
        if clock is not None:
            clock.advance(rows)
        write(folder / "progress", dict(stage=stage, rows=rows))

    with path.open("rb") as source:
        original = os.fstat(source.fileno())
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
    if prepare:
        from .quality import CheckedAggregate, filtered, scan
        from .scope_index import Recorder

        decision = folder / "decision"
        answer = None
        if decision.is_file():
            try:
                answer = json.loads(decision.read_text())
            except ValueError:
                raise Stop("changed") from None
            check(isinstance(answer, dict) and isinstance(answer.get("ticket"), str)
                  and answer.keys() <= {"ticket", "duplicates", "incomplete"}, "changed")
        options = set()
        if answer is not None:
            if answer.get("incomplete") == "exclude":
                options.add("incomplete")
            if answer.get("duplicates") == "remove":
                options.add("duplicates")

        # Recompute the complete audit from the same immutable bytes as the
        # tentative sums. Never trust cached counts or persist partial reports.
        stage = "confirming" if answer is not None else "processing"
        update(stage, 0)
        aggregate = CheckedAggregate(confirmed=answer is not None)
        recorder = Recorder(aggregate, path, meta, indexes, original)
        quality = scan(path, indexes, lambda _, count: update(stage, count),
                       aggregate=recorder, options=options)
        catalog_rows = catalog(path)
        summary = dict(quality=quality, selected=[catalog_rows[i][0] for i in indexes])
        if quality["incomplete"] or quality["duplicates"]:
            payload = [folder.name, meta["digest"], indexes, quality, "preparation-v1"]
            ticket = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            if answer is None:
                write(folder / "progress", dict(stage="review", ticket=ticket, **summary))
                return
            check(answer["ticket"] == ticket, "changed")
            check(answer.get("incomplete") in (("exclude",) if quality["incomplete"] else (None,)), "selection")
            check(answer.get("duplicates") in (("keep", "remove") if quality["duplicates"] else (None,)), "selection")
            check(not quality.get("unusable"), "selection")
        else:
            check(answer is None, "changed")
        summary["excluded"] = sorted(options)
        if quality.get("orderFeeConflict"):
            # A repeated order can invalidate charges on earlier rows, even if
            # the offending line is excluded. Discard all provisional sums.
            del recorder, aggregate
            result = analyze(path, indexes, update, row_filter=lambda rows, i: filtered(rows, i, options),
                             withhold_order_fees=True)
        else:
            if aggregate.error is not None:
                raise aggregate.error
            check(aggregate.book is not None, "changed")
            result = aggregate.book.finish(update)
        check(result["rows"] == quality["total"] - sum(quality[k] for k in options), "changed")
        # Keep the source selection and counts in the checksummed evidence.
        result["preparation"] = dict(quality=quality, excluded=summary["excluded"])
        summary["issues"] = dict(result["issues"])
        if not quality.get("orderFeeConflict"):
            recorder.publish(result)
    else:
        result = analyze(path, indexes, update)
    result["basis"] = BASIS
    result["digest"] = meta["digest"]
    write(folder / "report", result)
    with (folder / "report").open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    write(folder / "progress", dict(stage="ready", rows=result["rows"],
                                    checksum=checksum, basis=BASIS, **summary))


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024**2, 8 * 1024**2))
    os.umask(0o077)
    folder = Path(sys.argv[1])
    try:
        run(folder, clock=ImportClock(folder))
    except DateMeasure as exc:
        write(folder / "progress", dict(stage="failed", reason=exc.args[0], sheet=exc.sheet, cell=exc.cell))
    except Stop as exc:
        write(folder / "progress", dict(stage="failed", reason=exc.args[0]))
    except MemoryError:
        write(folder / "progress", dict(stage="failed", reason="import_memory"))
    except OSError as exc:
        reason = "import_output" if exc.errno == errno.EFBIG else "interrupted"
        write(folder / "progress", dict(stage="failed", reason=reason))
    except Exception:
        write(folder / "progress", dict(stage="failed", reason="format"))
