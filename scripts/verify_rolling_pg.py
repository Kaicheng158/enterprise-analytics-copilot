"""Opt-in local acceptance of >1M synthetic lines through HTTP and disposable PG17."""
import argparse
from http.client import HTTPConnection
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from scripts import studio_preview as preview, verify_studio_sync as sync
from scripts.verify_enterprise import check_rolling


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month-first", action="store_true", help="Exercise M/D/YYYY with an ambiguous prefix")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    preview.probe.check()
    port = 18856
    origin = f"http://127.0.0.1:{port}"

    def connection(host, requested_port, *, timeout):
        # Only change the test client's 20s read timeout, never worker limits.
        assert host == "127.0.0.1" and requested_port == port
        return HTTPConnection(host, port, timeout=970)

    with patch.multiple(sync, PORT=port, ORIGIN=origin), patch.multiple(sync.Browser, port=port, origin=origin):
        sync.state.free(port)
        with sync.disposable() as profile:
            preview.database(profile)
            with sync.web(profile, weekly_examples=preview.sample_files()):
                email = uuid4().hex + "@example.com"
                owner = sync.Browser(email)
                peer = owner.another(email)
                other = sync.Browser(uuid4().hex + "@example.com")
                project = sync.project(owner, "Synthetic rolling sales")
                with patch("scripts.verify_regions.HTTPConnection", connection):
                    start = perf_counter()
                    check_rolling(owner, peer, other, "/product-api/v2/projects/" + project,
                                  repeats=12, month_first=args.month_first)
                    print("HTTP scenario seconds", round(perf_counter()-start, 3))


if __name__ == "__main__":
    main()
