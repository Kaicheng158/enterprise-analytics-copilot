"""Unguided UAT. A fresh disposable app and local sample files only."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from scripts.region_demo import disposable, ROUND_TWO_ORIGIN
from tests.dataset_fixtures import workbook


PORT = int(ROUND_TWO_ORIGIN.rsplit(":", 1)[1])


def sample(version):
    if version not in (1, 2):
        raise ValueError("Unknown revision")
    rows = [["region", "revenue", "date"]]
    for i in range(24):
        month = f"{2024+i//12}-{i%12+1:02d}-01"
        amounts = (1200 + 11*i, 730 + 4*i, 511 + 8*i)
        if i == 23:
            amounts = (815, 870, 720) if version == 1 else (1550, 812, 742)
        for region, value in zip(("Central", "Coast", "North"), amounts, strict=True):
            rows.append([region, f"{value}.00", month])
    return rows


@contextmanager
def samples():
    with TemporaryDirectory(prefix="eac-round2-") as tmp:
        folder = Path(tmp)
        for version in (1, 2):
            rows = sample(version)
            dest = folder / f"v{version}"
            dest.mkdir()
            (dest / "sales.csv").write_text(
                "\n".join(",".join(row) for row in rows) + "\n", encoding="utf8"
            )
            (dest / "sales.xlsx").write_bytes(workbook(rows))
        yield folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve-synthetic", action="store_true", required=True)
    parser.parse_args()
    required = ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
    if not all(os.environ.get(key) for key in required) or os.environ["POSTGRES_PORT"] in {"5432", "15432"}:
        parser.error("Explicit disposable database settings required")
    with disposable(retention=True, round_two=True) as h, samples() as folder:
        print(f"Temporary samples: {folder}", flush=True)
        print(f"Round 2 PID {os.getpid()} · {ROUND_TWO_ORIGIN}/#login", flush=True)
        uvicorn.run(h.app, host="127.0.0.1", port=PORT, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
