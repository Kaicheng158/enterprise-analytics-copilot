"""Disposable PG17 and fresh Chrome only. No email service or model enabled."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import shutil
import subprocess

from scripts import studio_preview as preview, verify_studio_sync as sync

PORT = 18857
ORIGIN = f"http://127.0.0.1:{PORT}"


def exercise(profile, width):
    preview.database(profile)
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node required on PATH")
    from backend.auth.signup import Registration
    with sync.web(profile, weekly_examples=preview.sample_files(), registration=Registration(profile, None)):
        shell = preview.read_http("GET", "/studio/", 200)
        assert b'<meta name="enterprise-demo" content="synthetic">' in shell
        with TemporaryDirectory(prefix="eac-enterprise-ui-") as tmp:
            folder = Path(tmp).resolve()
            from backend.local_tables.operating_fixture import workbook
            (folder / "operating-trial.xlsx").write_bytes(workbook())
            (folder / "prices.csv").write_text(
                "Date,Product,Quantity,ListPrice,Discount,MaterialCost\n"
                "2026-03-11,SeaGlass,17,8,0,11\n2026-03-11,Zinc,9,24,0,12\n", encoding="utf-8")
            # Do not pass project secrets or service settings to the browser.
            env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "EAC_CHROME") if k in os.environ}
            result = subprocess.run([node, Path(__file__).with_name("enterprise_browser.cjs"), folder, str(width)],
                                    env=env, capture_output=True, text=True, timeout=155,
                                    stdin=subprocess.DEVNULL)
            frame = json.loads(result.stdout)
            if result.returncode:
                print("FAIL browser", width, frame.get("stage"), frame.get("code"), flush=True)
                raise AssertionError("Browser rehearsal failed")
            assert frame == {"width": width, "active": 2, "exposures": 4, "localQuestions": 2, "fileChecks": 4, "rollingChecks": 2}
            print("PASS browser", width, "registration, new project, refund attribution +80/-20,",
                  "unit save blocked, V1/V2, file check, three-week replay and correction, weekly handoff, investigation, draft and local CSV", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    try:
        preview.probe.check()
        with patch.multiple(sync, PORT=PORT, ORIGIN=ORIGIN):
            sync.state.free(PORT)
            # Six files per viewport. Do not exhaust or bypass the eight-file
            # service-wide limit by sharing one profile between independent runs.
            for width in (1320, 390):
                with sync.disposable() as profile:
                    exercise(profile, width)
    except preview.probe.Blocked as exc:
        print("BLOCKED", exc)
        return 1
    except Exception as exc:
        frame = exc.__traceback__
        while frame:
            print(type(exc).__name__, Path(frame.tb_frame.f_code.co_filename).name, frame.tb_lineno)
            frame = frame.tb_next
        return 1
    print("PASS disposable instance closed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
