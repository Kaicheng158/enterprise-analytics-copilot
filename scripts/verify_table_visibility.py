"""SG-R: control the access boundary between a completed answer and its audit."""

from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.verify_table_brief import inputs, Account, isolated, running, chrome
from tests.test_table_objectives import CASES


def run():
    with TemporaryDirectory() as folder, isolated(persistent=True) as profile, running(profile):
        path, indexes, *_ = next(iter(inputs(Path(folder))))
        task = "\n".join(f"{j}. {text}" for j, text in enumerate(CASES[0], 1))
        client = Account()
        checks = []
        for event in ("resume", "offline", "defect"):
            code, log = chrome(client, dict(
                file=str(path), indexes=indexes, narrow=True, questions=[task],
                audit=True, reopen=True, boundaryProbe=event))
            outcome = log[0] if log else {}
            probe = outcome.get("boundary", {})
            panels = outcome.get("panels", [])
            invalid = sum(not p["ok"] for p in panels)
            print(event, "rc", code, "reason", outcome.get("reason"), "panels", len(panels),
                  "faults", invalid, "state", probe, flush=True)
            if outcome.get("geometry"):
                print("first fault", outcome["geometry"]["faults"][:1], flush=True)
            once = probe.get("asks") == 1
            complete = not code and len(log)==2 and log[-1]["stage"]=="done"
            if event == "resume":
                checks.append(once and complete and probe.get("covered")==37 and probe.get("verified")
                              and outcome["width"] and len(panels)==37 and not invalid
                              and all(p["unit"] for p in panels))
            elif event == "offline":
                checks.append(once and code and probe.get("covered")==37 and not panels
                              and outcome.get("reason")=="access" and probe.get("cleared"))
            else:
                checks.append(once and complete and len(panels)==37 and invalid==1)
        assert all(checks), checks


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    run()
