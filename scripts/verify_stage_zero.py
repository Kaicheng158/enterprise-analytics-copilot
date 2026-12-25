"""Offline stage 0 regression entry point. No live runs, server starts or state changes."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def fingerprint(paths):
    digest = sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="Include the complete offline Python suite")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions required")

    for key, paths in (
        ("studio", [p for p in (ROOT/"frontend/studio").glob("*") if p.is_file()]),
        ("migrations", list((ROOT/"migrations").glob("*.sql"))),
        ("tables", list((ROOT/"backend/local_tables").glob("*.py"))),
    ):
        print(key, len(paths), fingerprint(paths), flush=True)
    python = [sys.executable, "-B", "-m"]
    tests = ["tests.test_pricing_contract", "tests.test_ranking_integrity", "tests.test_weekly",
             "tests.test_worker_memory", "tests.test_studio_pressure", "tests.test_table_preview", "tests.test_clean_export"]
    files = sorted((ROOT/"frontend/studio/tests").glob("*.mjs"))
    workspace = sorted((ROOT/"frontend/workspace/tests").glob("*.test.js"))
    checks = [
        ("Synthetic reconciliations", [*python, "scripts.verify_weekly"]),
        ("Pricing, ranking, weekly evidence, contention, preview and export", [*python, "unittest", *tests]),
        ("Studio and workspace", ["node", "--test", *map(str, files+workspace)]
         if files and workspace and shutil.which("node") else None),
    ]
    if args.full:
        checks.append(("All offline tests", [*python, "unittest", "discover", "-s", "tests"]))
    failed = []
    for name, command in checks:
        print("\n" + name, flush=True)
        if command is None or subprocess.run(command, cwd=ROOT).returncode:
            failed.append(name)
    if failed:
        print("Failed or unavailable:", ", ".join(failed), file=sys.stderr)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
