"""Read original cells or replay a prepared dataset outside the web process and the planner."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import resource
import signal
import subprocess
import sys
import time
from zipfile import ZipFile

from backend.worker_memory import preview_sample
from .reader import (
    MAX_BYTES, MAX_COLS, MAX_ROWS, Stop, catalog, cells, check, shared_strings, tables, work_units,
)

PAGE_ROWS = 50
MAX_PAGE_BYTES = 4 * 1024**2
# Internal scope replay can rebuild the same private aggregate as a full
# import. Never use these bounds for a user-addressable preview or export.
MAX_REPLAY_BYTES = 8 * 1024**2
# Never expose a parser exception, sheet value or OS error on the error channel.
_ERRORS = {2: "preview_format", 3: "changed", 4: "preview_size", 6: "export_size"}


def _window(rows, offset, limit, column):
    """Keep worksheet coordinates even when XLSX omits an entire blank row."""
    height = width = 0
    page = {}
    for number, row in rows:
        check(number <= MAX_ROWS + 64 and len(row) <= MAX_COLS, "limit")
        height, width = number, max(width, len(row))
        if offset < number <= offset + limit:
            page[number - 1] = row[column:]
    check((offset == 0 or offset < height) and (column == 0 or column < width), "selection")
    return height, width, page


def _grid(path, part, offset, limit, column):
    formulas = []
    if part is None:
        for _, _, records in tables(path, [0], lambda *_: None, preserve=True):
            height, width, page = _window(
                ((n, row) for n, row, _ in records), offset, limit, column
            )
    else:
        with ZipFile(path) as archive:
            height, width, page = _window(cells(archive, part), offset, limit, column)
            needed = {int(c[1]) for row in page.values() for c in row if c and c[0] == "s"}
            strings = shared_strings(archive, needed) if needed else {}
        for i, row in page.items():
            for j, cell in enumerate(row):
                if cell is None:
                    row[j] = ""
                    continue
                kind, value, formula = cell
                # Use stored values, including error literals. Never evaluate formulas.
                row[j] = strings[int(value)] if kind == "s" else value
                if formula:
                    formulas.append([i, column + j])
    grid = []
    for i in range(offset, min(offset + limit, height)):
        row = page.get(i, [])
        grid.append(row + [""] * (width - column - len(row)))
    return dict(total_rows=height, total_columns=width, rows=grid, formulas=formulas)


def build_page(path, digest, until, selected, sheet, offset=0, limit=PAGE_ROWS, column=0,
               preparation=None, export=None, restrictions=None, verify_only=False):
    check(0 <= offset < MAX_ROWS + 64 and 1 <= limit <= PAGE_ROWS
          and 0 <= column < MAX_COLS, "selection")
    check(not path.is_symlink() and path.is_file() and path.stat().st_size <= MAX_BYTES, "changed")
    original = path.stat()
    with path.open("rb") as source:
        check(hashlib.file_digest(source, "sha256").hexdigest() == digest, "changed")
    if verify_only:
        # A cached private replay still requires the original immutable bytes.
        check(restrictions is not None and preparation is not None and not export, "selection")
        latest = path.stat()
        check(original.st_ino == latest.st_ino and original.st_ctime_ns == latest.st_ctime_ns, "changed")
        return True
    sheets = catalog(path)
    if sheet is None and export is None:
        sheet = selected[0] if selected else 0
    if sheet is not None:
        check(0 <= sheet < len(sheets), "selection")
    if restrictions is not None:
        from .decision_scope import recalculate
        from .scope_index import lookup

        check(preparation is not None and not export, "selection")
        replay = lookup(path, digest, until, preparation)
        result = recalculate(path, selected, preparation, restrictions, replay=replay)
    elif preparation is None:
        check(export is None, "selection")
        result = _grid(path, sheets[sheet][1], offset, limit, column)
        visible = range(len(sheets))
    else:
        from .clean_view import cleaned_output

        check(selected and (sheet is None or sheet in selected), "selection")
        result = cleaned_output(path, sheets, selected, preparation, sheet, offset, limit, column, export)
        visible = selected
    latest = path.stat()
    check(original.st_ino == latest.st_ino and original.st_ctime_ns == latest.st_ctime_ns, "changed")
    if export or restrictions is not None:
        return result
    return dict(result, sheet=sheet, column=column, offset=offset, limit=limit,
                selected=selected, until=until,
                sheets=[dict(index=i, name=sheets[i][0]) for i in visible])


def _replay_units(path, options):
    # Only the server's verified import can grant extra replay time. Source
    # coordinates include excluded rows. Never trust the requested page.
    preparation = options.get("preparation")
    if preparation and getattr(path, "suffix", None) == ".csv" and not options.get("verify_only"):
        sources = preparation.get("sources", ())
        if len(sources) == 1:
            end = sources[0].get("end")
            if type(end) is int and 1 < end <= MAX_ROWS + 64:
                return work_units(min(MAX_ROWS, end - 1))
    return 1


def isolated_page(path, **options):
    """Only release a finished, size-bounded result. No cache files."""
    bound, timeout = MAX_PAGE_BYTES, 60
    if options.get("export"):
        from .clean_view import MAX_EXPORT_BYTES

        bound, timeout = MAX_EXPORT_BYTES, 240
    elif options.get("restrictions") is not None:
        bound, timeout = MAX_REPLAY_BYTES, 240
    return isolated_result("backend.local_tables.preview", path, options, bound, timeout * _replay_units(path, options))


def _communicate(child, request, start, timeout, memory_mib):
    # A 3M-ID predecessor index can be 64 MB. Re-entering communicate()
    # without input after a short timeout can leave a partially written pipe
    # unreadable forever. Use a single writer/reader while the caller enforces
    # the same memory and wall limits. No side files with private tokens.
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="eac-pipe") as pool:
        exchange = pool.submit(child.communicate, input=request)
        try:
            while True:
                remaining = timeout - (time.monotonic() - start)
                if remaining <= 0:
                    raise Stop("resource")
                try:
                    payload, _ = exchange.result(timeout=min(0.25, remaining))
                    return payload
                except TimeoutError:
                    if sys.platform == "darwin" and child.poll() is None:
                        rss = preview_sample(child)
                        if child.poll() is None and (rss is None or not 0 < int(rss) <= memory_mib * 1024):
                            raise Stop("resource") from None
        finally:
            # Close the child end of both pipes *before* joining the thread.
            if child.poll() is None:
                child.kill()


def isolated_result(module, path, options, bound, timeout):
    """Run allowlisted readers with bounded output, memory and wall time."""
    check(module in ("backend.local_tables.preview", "backend.local_tables.weekly",
                     "backend.local_tables.operating_import"), "resource")
    cmd = [sys.executable, "-B", "-m", module, str(path)]
    replay = module == "backend.local_tables.preview" and options.get("restrictions") is not None
    memory_mib = 768 if replay or module == "backend.local_tables.operating_import" else 512
    start = time.monotonic()
    try:
        with subprocess.Popen(
            cmd, cwd=Path(__file__).resolve().parents[2],
            env={"PATH": "/usr/bin:/bin", "PYTHONNOUSERSITE": "1", "PYTHONIOENCODING": "utf-8"},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        ) as child:
            payload = _communicate(child, json.dumps(options).encode(), start, timeout, memory_mib)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Stop("resource") from None
    if child.returncode in _ERRORS:
        raise Stop(_ERRORS[child.returncode])
    check(child.returncode == 0 and 0 < len(payload) <= bound, "resource")
    return payload


if __name__ == "__main__":
    options = json.load(sys.stdin)
    replay = options.get("restrictions") is not None
    cpu, wall = (200, 240) if options.get("export") or replay else (55, 60)
    units = _replay_units(Path(sys.argv[1]), options)
    resource.setrlimit(resource.RLIMIT_CPU, (cpu * units, cpu * units))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform != "darwin":
        memory = (768 if replay else 512) * 1024**2
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    signal.alarm(wall * units)
    try:
        result = build_page(Path(sys.argv[1]), **options)
        if not options.get("export"):
            result = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            if len(result) > (MAX_REPLAY_BYTES if replay else MAX_PAGE_BYTES):
                sys.exit(4)
        sys.stdout.buffer.write(result)
    except MemoryError:
        sys.exit(5)
    except Stop as exc:
        sys.exit({"changed": 3, "export_size": 6}.get(str(exc), 2))
    except Exception:
        sys.exit(2)
