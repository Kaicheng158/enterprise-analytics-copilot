"""Exercise the hybrid selector on a disposable PG17 profile. No real keys or outbound model."""
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from uuid import uuid4

from backend.auth.signup import Registration
from backend.local_tables import engine, live_studio, model_access
from backend.local_tables.hybrid_budget import create
from backend.local_tables.operating_fixture import workbook
from scripts import studio_preview as preview, verify_studio_sync as sync
from scripts.verify_enterprise_browser import PORT, ORIGIN
from tests.test_practice_deepseek import QUESTIONS, proposal


def exercise(profile):
    preview.database(profile)
    path = profile.root / "qa" / "usage.sqlite"
    create(path, profile.root, expires=int(time.time()) + 3600, daily=20, total=50)
    dummy = "sk-" + uuid4().hex
    credentials = live_studio.DeepSeekPlannerSettings(enabled=True, api_key=dummy)
    access = model_access.ModelAccess(profile, credentials, path)
    source = profile.root / "operating-trial.xlsx"
    source.write_bytes(workbook())
    catalog = live_studio.catalog(engine.analyze(source, [0], lambda *_: None))
    calls = []

    class Recorder:
        def open(self, request, timeout):
            assert request.full_url == live_studio.ENDPOINT
            assert request.get_header("Authorization") == "Bearer " + dummy
            i = len(calls)
            messages = json.loads(request.data)["messages"]
            assert len(messages) == 2 and messages[0]["content"] == live_studio.PROMPT
            assert json.loads(messages[1]["content"]) == {"question": QUESTIONS[i], "catalog": catalog}
            calls.append(i)
            choice = dict(finish_reason="stop", message=dict(role="assistant", content=json.dumps(proposal(i))))
            usage = dict(prompt_tokens=100, completion_tokens=50, total_tokens=150)
            return BytesIO(json.dumps(dict(model="deepseek-flash", id="stub", choices=[choice], usage=usage)).encode())

    guides = []
    original = access.ask

    def checked(*args, **kwargs):
        i = len(calls)
        result = original(*args, **kwargs)
        if result.get("guidance") == "forecast-method-v1":
            assert i == len(calls) == 0 and "planning" not in result
            assert result["context"]["forecast_guidance"]["horizon"] == "two"
            guides.append(result["context"]["forecast_guidance"]["question"])
            return result
        assert result["panels"][0]["value"] == ("-595.00", "-595.00", "-490.00", "-490.00", "210.00")[i]
        assert result["focus"]["pulse"] == "fortnight" and not result["focus"]["local"]
        assert result["rows"] == (14 if i == 4 else 28)
        return result

    node = shutil.which("node")
    assert node
    with (patch.object(live_studio, "build_opener", return_value=Recorder()),
          patch.object(model_access, "configured_access", return_value=access),
          patch.object(access, "ask", side_effect=checked),
          sync.web(profile, weekly_examples=preview.sample_files(), registration=Registration(profile, None))):
        for width in (390, 1320):
            calls.clear()
            guides.clear()
            with TemporaryDirectory(prefix="eac-enterprise-ui-") as tmp:
                folder = Path(tmp).resolve()
                shutil.copyfile(source, folder / source.name)
                (folder / "questions.json").write_text(json.dumps(QUESTIONS))
                run = subprocess.run(
                    [node, Path(__file__).with_name("enterprise_browser.cjs"), folder, str(width), "--simulated-planner"],
                    env={k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "EAC_CHROME") if k in os.environ},
                    capture_output=True, text=True, timeout=155, stdin=subprocess.DEVNULL)
                result = json.loads(run.stdout)
                assert run.returncode == 0 and result == dict(width=width, simulated=5), (result.get("stage"), result.get("code"))
                assert calls == list(range(5))
                assert guides == ["choice", "test"]
                print("PASS", width, "two local forecast method turns, simulated balance still 5/5", flush=True)
                print("PASS", width, "synthetic signup, Pricing, 5 simulated plans, follow-ups, 5 to 0", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    preview.probe.check()
    with patch.multiple(sync, PORT=PORT, ORIGIN=ORIGIN):
        sync.state.free(PORT)
        with sync.disposable() as profile:
            exercise(profile)
    print("PASS disposable instance closed")
