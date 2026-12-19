"""Compare the real Workspace and Studio in fresh local Chrome profiles."""

from datetime import timedelta
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4

from scripts.studio_checks import (StudioClient, PASSWORD, counts, data, disposable,
                                   local_server, project)


def journey(narrow, lang, baseline, record):
    with disposable(retention=True, studio=True) as h, local_server(h, 8816), tempfile.TemporaryDirectory() as tmp:
        auth = h.app.state.auth_service
        clock = auth._clock
        options = dict(lang=lang, narrow=narrow, baseline=baseline, shots=os.getenv("EAC_AUTH_SHOTS"))
        if not baseline:
            owner = StudioClient(h)
            pid = project(owner, "A1-private")
            rid = owner.upload(pid, data["sample"](0), "csv").split("/")[-2]
            key = str(uuid4())
            owner.call(f"/product-api/v2/projects/{pid}/studio",
                       dict(id=key, revision=rid, question="Sales trend"))
            options.update(pid=pid, uid=key)
        with subprocess.Popen(["node", "scripts/monthly_brief_browser.cjs", tmp, "studio-auth"],
                              text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                print(json.dumps(dict(pwd=PASSWORD, studio=options)), file=proc.stdin, flush=True)
                for row in proc.stdout:
                    msg = json.loads(row)
                    if "clock" in msg:
                        # Exercise the actual expiry check without changing host or PG time.
                        auth._clock = (lambda: clock()+timedelta(days=2)) if msg["clock"] else clock
                        print("ready", file=proc.stdin, flush=True)
                    elif "step" in msg:
                        record["steps"].append(msg["step"])
                    elif "digest" in msg:
                        record["screens"][msg["page"]] = msg["digest"]
                    elif "different" in msg:
                        record["different"] = msg["different"]
                assert proc.wait(timeout=8) == 0
            finally:
                auth._clock = clock
                if proc.poll() is None:
                    proc.terminate()
        if baseline:
            assert record.get("different") is True
        else:
            assert record["steps"] == ["login", "register", "controls", "create", "exit",
                                       "enter", "resume", "expired", "isolation", "legacy"]
            counts(h, 1)


def verify(output: Path, baseline=False):
    if not __debug__:
        raise RuntimeError("Require assertions")
    failed = False
    with output.open("x") as log:
        for narrow in (False, True):
            for lang in ("en", "zh-CN"):
                start = time.monotonic()
                result = dict(narrow=narrow, lang=lang, steps=[], screens={})
                try:
                    journey(narrow, lang, baseline, result)
                    assert time.monotonic()-start <= 300
                except Exception as error:
                    failed = True
                    result["error"] = type(error).__name__
                result["seconds"] = round(time.monotonic()-start, 3)
                print(json.dumps(result), file=log, flush=True)
                print(lang, narrow, len(result["steps"]), result.get("error"), result["seconds"], flush=True)
    if failed:
        raise SystemExit(1)
