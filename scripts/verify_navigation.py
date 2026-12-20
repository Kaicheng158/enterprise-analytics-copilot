"""N1. Launch a fresh loopback app, disposable database and Chrome profile per journey."""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time

def journey(locale, narrow, steps):
    # Parser spawn must not initialize the disposable server in the child.
    from scripts.demo_monthly_brief import sample
    from scripts.region_demo import disposable
    from scripts.verify_monthly_brief import PASSWORD, data, observe
    from scripts.verify_regions import Client, live

    fmt = "csv" if locale == "en" else "xlsx"
    filename = "2025-sales." + fmt
    with disposable() as h, live(h), TemporaryDirectory(prefix="nav-") as folder:
        Client(h)
        Client(h, "other@example.com")
        (Path(folder) / filename).write_bytes(data["encode"](sample(), fmt))
        (Path(folder) / "invalid.csv").write_bytes(b"wrong,column\na,b\n")
        proc = subprocess.run(
            ["node", "scripts/monthly_brief_browser.cjs", folder, "navigation"],
            input=json.dumps(dict(file=filename, locale=locale, narrow=narrow, pwd=PASSWORD)) + "\n",
            text=True, stdout=subprocess.PIPE, timeout=185,
        )
        for raw in proc.stdout.splitlines():
            row = json.loads(raw)
            if "failure" in row:
                break
            assert set(row) == {"step", "asks", "regions", "resumes"}
            assert row["step"] == len(steps) + 1
            steps.append(row)
        assert proc.returncode == 0 and len(steps) == 8
        assert observe(h) == dict(jobs=2, bindings=2, tools=2, receipts=4)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    passed = 0
    with args.output.open("x") as log:
        for narrow in (False, True):
            for locale in ("en", "zh-CN"):
                steps = []
                start = time.monotonic()
                error = None
                try:
                    journey(locale, narrow, steps)
                    assert time.monotonic() - start <= 180
                except Exception as exc:
                    error = type(exc).__name__
                    if len(steps) == 8:
                        steps.pop()
                count = len(steps)
                passed += count
                for index in range(count + 1, 9):
                    steps.append(dict(step=index, error=error if index == count + 1 else "blocked"))
                result = dict(locale=locale, narrow=narrow, passed=count, steps=steps,
                              seconds=round(time.monotonic() - start, 3))
                print(json.dumps(result), file=log, flush=True)
                print(locale, narrow, count, result["seconds"], flush=True)
    raise SystemExit(int(passed != 32))


if __name__ == "__main__":
    main()
