"""Isolated import process. No credentials, network clients or user code."""

import hashlib
import json
import os
from pathlib import Path
import resource
import sys

from .engine import analyze
from .reader import Stop, catalog, check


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
    if not selected.exists():
        sheets = catalog(path)
        write(folder / "progress", dict(stage="choose", sheets=[s[0] for s in sheets]))
        return
    result = analyze(path, json.loads(selected.read_text()), update)
    result["digest"] = meta["digest"]
    write(folder / "report", result)
    update("ready", result["rows"])


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (200, 200))
    resource.setrlimit(resource.RLIMIT_FSIZE, (8 * 1024**2, 8 * 1024**2))
    os.umask(0o077)
    folder = Path(sys.argv[1])
    try:
        run(folder)
    except Stop as exc:
        write(folder / "progress", dict(stage="failed", reason=exc.args[0]))
    except Exception:
        write(folder / "progress", dict(stage="failed", reason="format"))
