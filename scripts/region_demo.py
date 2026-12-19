"""Regional follow-up on a separate loopback port. Only the newly created synthetic database is disposable."""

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
from scripts.demo_monthly_brief import sample
from scripts.migrate import connect_kwargs
from tests.dataset_fixtures import workbook
from tests.db.test_product_dataset_upload import ProductDatasetUploadDatabaseTests

ORIGIN = "http://127.0.0.1:8796"
STUDIO_ORIGIN = "http://127.0.0.1:8816"
ROUND_TWO_ORIGIN = "http://127.0.0.1:8806"


@contextmanager
def disposable(grant=None, *, retention=False, round_two=False, studio=False):
    origin = ROUND_TWO_ORIGIN if round_two else ORIGIN
    cookie = "eac_round_two" if round_two else "eac_workspace_uat"
    if studio:
        # A fresh disposable instance must not replace a previous UAT session cookie.
        origin, cookie = STUDIO_ORIGIN, "eac_studio_d_" + secrets.token_hex(8)
    if connect_kwargs()["host"] not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Use an isolated loopback PostgreSQL instance")
    fixture = ProductDatasetUploadDatabaseTests
    try:
        fixture.setUpClass()
        h = fixture("runTest")
        with TemporaryDirectory(prefix="regional-private-") as storage:
            h.app = create_local_product_facade_app(
                auth_settings=LocalAuthSettings(
                    enabled=True, allowed_origin=origin, cookie_name=cookie,
                    rate_limit_secret=SecretStr(secrets.token_hex(32)),
                ),
                authorization_settings=ProjectAuthorizationSettings(enabled=True),
                product_settings=ProductFacadeSettings(enabled=True, allowed_origin=origin),
                dataset_settings=ProductDatasetSettings(
                    enabled=True,
                    storage_root=storage,
                    idempotency_secret=SecretStr(secrets.token_hex(32)),
                ),
                connection_factory=h.connections,
                retention_enabled=retention, studio_enabled=studio,
                brief_enabled=True, region_enabled=True, region_grant=grant,
            )
            yield h
    finally:
        fixture.doClassCleanups()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve-synthetic", action="store_true", required=True)
    parser.add_argument("--with-retention", action="store_true")
    args = parser.parse_args()
    with disposable(retention=args.with_retention) as h, TemporaryDirectory(prefix="regional-samples-") as samples:
        rows = sample()
        (Path(samples) / "sales.csv").write_text(
            "\n".join(",".join(row) for row in rows) + "\n", encoding="utf8"
        )
        (Path(samples) / "sales.xlsx").write_bytes(workbook(rows))
        print("Temporary synthetic files:", samples, flush=True)
        print(
            "Register a disposable local account at http://127.0.0.1:8796/#login",
            flush=True,
        )
        print(
            "Open Data Library, select a version, then choose Analyze this version.",
            flush=True,
        )
        uvicorn.run(
            h.app, host="127.0.0.1", port=8796, access_log=False, proxy_headers=False
        )


if __name__ == "__main__":
    main()
