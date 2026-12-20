"""Live recovery checks run exclusively on new synthetic Studio profiles."""

import argparse
import json
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
import time

from scripts.studio_auth_checks import instance


def verify(path):
    if not __debug__:
        raise RuntimeError("Assertions required")
    total = 0
    with path.open("x") as log:
        for narrow in (False, True):
            for lang in ("en", "zh-CN"):
                record = dict(lang=lang, narrow=narrow, passed=0)
                start = time.monotonic()
                try:
                    with instance(True), TemporaryDirectory() as root:
                        proc = subprocess.run(
                            ["node", "scripts/monthly_brief_browser.cjs", root, "auth-line"],
                            text=True,
                            capture_output=True,
                            input=json.dumps(
                                dict(
                                    studio=dict(recovery=True, narrow=narrow, lang=lang),
                                    pwd=secrets.token_urlsafe(24),
                                )
                            )
                            + "\n",
                            timeout=295,
                        )
                        for line in proc.stdout.splitlines():
                            event = json.loads(line)
                            if "step" in event:
                                assert event["step"] == record["passed"] + 1
                                record["passed"] += 1
                        assert proc.returncode == 0 and record["passed"] == 8
                    assert time.monotonic() - start <= 300
                    total += 8
                except Exception as e:
                    record["failed"] = type(e).__name__
                record["seconds"] = round(time.monotonic() - start, 3)
                print(json.dumps(record), file=log, flush=True)
                print(record, flush=True)
    raise SystemExit(int(total != 32))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    verify(parser.parse_args().output)
