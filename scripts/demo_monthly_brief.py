"""One opt-in local demo. Only the newly created synthetic database is disposable."""

import argparse
from contextlib import contextmanager
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory

import uvicorn
from pydantic import SecretStr

from backend.auth.settings import LocalAuthSettings
from backend.authorization import ProjectAuthorizationSettings
from backend.local_product_facade_app import create_local_product_facade_app
from backend.product_facade.models import ProductDatasetSettings, ProductFacadeSettings
from scripts.migrate import connect_kwargs
from tests.dataset_fixtures import workbook
from tests.db.test_product_dataset_upload import ProductDatasetUploadDatabaseTests


def sample():
    rows = [["region", "revenue", "date"]]
    for i in range(24):
        month = f"{2024+i//12}-{i%12+1:02d}-01"
        rows.extend(
            [
                ["East", str(1000 + 10 * i if i < 23 else 500), month],
                ["West", str(800 + 5 * i), month],
            ]
        )
    return rows


@contextmanager
def disposable():
    if connect_kwargs()["host"] not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Use an isolated loopback PostgreSQL instance")
    fixture = ProductDatasetUploadDatabaseTests
    try:
        fixture.setUpClass()
        h = fixture("runTest")
        with TemporaryDirectory(prefix="brief-private-") as storage:
            h.app = create_local_product_facade_app(
                auth_settings=LocalAuthSettings(
                    enabled=True, rate_limit_secret=SecretStr(secrets.token_hex(32))
                ),
                authorization_settings=ProjectAuthorizationSettings(enabled=True),
                product_settings=ProductFacadeSettings(enabled=True),
                dataset_settings=ProductDatasetSettings(
                    enabled=True,
                    storage_root=storage,
                    idempotency_secret=SecretStr(secrets.token_hex(32)),
                ),
                connection_factory=h.connections,
                brief_enabled=True,
            )
            yield h
    finally:
        fixture.doClassCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve-synthetic", action="store_true", required=True)
    parser.parse_args()
    with disposable() as h, TemporaryDirectory(prefix="brief-samples-") as samples:
        rows = sample()
        (Path(samples) / "sales.csv").write_text(
            "\n".join(",".join(row) for row in rows) + "\n", encoding="utf8"
        )
        (Path(samples) / "sales.xlsx").write_bytes(workbook(rows))
        print("Temporary synthetic files:", samples, flush=True)
        print(
            "Register a disposable local account at http://127.0.0.1:8775/#login",
            flush=True,
        )
        print(
            "Then open http://127.0.0.1:8775/dataset-upload/ in the same tab.",
            flush=True,
        )
        uvicorn.run(
            h.app, host="127.0.0.1", port=8775, access_log=False, proxy_headers=False
        )


if __name__ == "__main__":
    main()
