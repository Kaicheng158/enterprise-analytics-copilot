"""Launch Studio D only against a newly provisioned local test database."""

import argparse
import os


def main():
    import uvicorn

    from scripts.region_demo import disposable, STUDIO_ORIGIN
    from scripts.uat_round_two import samples

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve-synthetic", action="store_true", required=True)
    parser.parse_args()
    keys = ("POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD")
    if (not all(os.environ.get(k) for k in keys) or os.environ["POSTGRES_HOST"] != "127.0.0.1"
            or int(os.environ["POSTGRES_PORT"]) <= 15432):
        parser.error("Explicit disposable loopback settings required")
    with disposable(retention=True, studio=True) as fixture, samples() as folder:
        print(f"Temporary synthetic samples: {folder}", flush=True)
        print(f"Studio D: {STUDIO_ORIGIN}/studio/ · Ctrl+C removes this instance", flush=True)
        uvicorn.run(fixture.app, host="127.0.0.1", port=8816, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
