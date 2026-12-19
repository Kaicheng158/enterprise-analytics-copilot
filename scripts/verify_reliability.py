"""EN-02. Read-only browser journeys against a newly provisioned synthetic 8836 instance."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4


def probe(profile, row, baseline):
    # Spawned parsers re-import this module. Keep server and driver setup in the parent.
    from scripts.monthly_diagnostics import read_frame
    from scripts.studio_restart_checks import Fixtures, Session
    from scripts.verify_history import create, project
    from scripts.verify_regions import counts, data, PASSWORD
    from scripts.verify_views import snapshot
    from scripts.upload_observer import upload

    owner = Session(Fixtures)
    pid = project(owner, "Reliability")
    base = "/product-api/v2/projects/"+pid
    fmt = row["fmt"]
    with upload(row, 1):
        url = owner.upload(pid, data["sample"](0), fmt)
    revision = url.split("/")[-2]
    with upload(row, 2):
        sibling = owner.upload(pid, data["sample"](1), fmt).removesuffix("/briefs")
    case = dict(control=row["control"], pid=pid, revision=revision, baseline=baseline, page=row["page"])
    if row["page"] == "studio":
        uid = str(uuid4())
        response = owner.call(base+"/studio", dict(id=uid, revision=revision, question="销售趋势和异常月份"))
        item = base+"/studio/"+uid
        pinned = owner.call(item, dict(action="pin", version=1))
        assert len(pinned["doc"]["pins"]) == 1 and response["facts"]["delta"] == "-71500"
        forbidden = [item]
        case.update(uid=uid)
        n = 1
    else:
        parent = create(owner, url, "销售额环比")
        regions = url+"/"+parent+"/regions"
        child = create(owner, regions, data["CASES"][0][0])
        forbidden = [url+"/"+parent, regions+"/"+child]
        case.update(parent=parent, child=child)
        n = 2
    counts(profile, n)
    before = snapshot(profile)
    case["hashes"] = [r[3] for r in before]
    assert len(set(case["hashes"])) == 2*n
    path = url.removesuffix("/briefs")
    with tempfile.TemporaryDirectory() as folder, subprocess.Popen(
        ["node", "scripts/monthly_brief_browser.cjs", folder, "reliability"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as proc:
        def reply(message):
            print(message if isinstance(message,str) else json.dumps(message), file=proc.stdin, flush=True)

        try:
            reply(dict(studio=case, pwd=PASSWORD))
            for step in ([1, 4] if baseline else range(1, 7)):
                msg = read_frame(proc.stdout)
                if step == 2:
                    diag = msg.get("diagnostics", {})
                    assert set(diag) <= {"clear_ms","paused_ms","released_ms","failed_ms","stage","view","unsafe"}
                    assert all(type(v) in (bool, int) or v in {
                        "dispatch","intercept","mask","deadline","release","wake",
                        "stopped","masked","visible","missing","unknown"} for v in diag.values())
                    row["probe"] = diag
                if msg["step"] == 0:
                    raise RuntimeError("wake probe failed")
                assert msg["step"] == step
                if step == 2 and row["control"]:
                    counts(profile, n)
                    assert snapshot(profile) == before and msg["writes"] == 0
                    reply("next")
                    assert proc.wait(timeout=8) == 0
                    row["safe_stop"] = True
                    return
                if step == 2:
                    row["wake_ms"] = int(msg["wake_ms"])
                    assert 0 < row["wake_ms"] <= 10000
                if step == 3:
                    row["reopen_ms"] = int(msg["reopen_ms"])
                    assert 0 < row["reopen_ms"] <= 10000
                    row["offline_ms"] = int(msg["offline_ms"])
                    assert row["offline_ms"] <= 1000
                if step == 4:
                    with profile.connections() as c, c.transaction():
                        cutoff = c.execute("""UPDATE dataset_store.asset_revisions a
                            SET retention_until=clock_timestamp()+interval '2 seconds'
                            FROM dataset_store.dataset_revisions d
                            WHERE a.project_id=%s AND a.project_id=d.project_id AND a.revision_id=d.asset_revision_id
                              AND d.dataset_revision_id=%s RETURNING a.retention_until""", (pid, revision)).fetchone()[0]
                    assert owner.call(path)["state"] == "ready"
                    with profile.connections() as c:
                        left = float(c.execute("SELECT extract(epoch FROM %s-clock_timestamp())", (cutoff,)).fetchone()[0])
                    assert 0 < left <= 2
                    time.sleep(left)
                    reply("measure")
                    measured = read_frame(proc.stdout)
                    with profile.connections() as c:
                        elapsed = float(c.execute("SELECT extract(epoch FROM clock_timestamp()-%s)", (cutoff,)).fetchone()[0])
                    row["cleared"] = measured["cleared"] is True
                    row["since_expiry_ms"] = round(elapsed*1000)
                    row["still_visible"] = measured["stillVisible"]
                    if not row["cleared"] or row["still_visible"] is not False or not 0 <= elapsed <= 12:
                        if baseline:
                            reply("next")
                        raise AssertionError("stale view")
                if step == 5:
                    for route in [path, path+"/preview", *forbidden]:
                        owner.call(route, expected=(404, 409) if route.endswith(case.get("uid","!")) else (404,))
                    assert owner.call(sibling)["state"] == "ready"
                if step == 6:
                    counts(profile, n)
                    assert snapshot(profile) == before and msg["writes"] == 0
                    row.update(product_reads=int(msg["reads"]), writes=0, extra_jobs=0, extra_aggregates=0, extra_receipts=0)
                reply("next")
                if step == 6 or (baseline and step == 4):
                    assert proc.wait(timeout=8) == 0
                row["passed"].append(step)
        finally:
            if proc.poll() is None:
                proc.stdin.close()
                try:
                    proc.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    proc.terminate()


def main():
    from scripts.studio_restart_checks import fresh
    from scripts.wake_observer import observed

    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--baseline", action="store_true")
    mode.add_argument("--deadline-control", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    total = 0
    with args.output.open("x") as log:
        for fmt in (["csv"] if args.baseline or args.deadline_control else ["csv", "xlsx"]):
            for page in (["workspace"] if args.deadline_control else ["workspace","studio"]):
                row = dict(fmt=fmt, page=page, passed=[], baseline=args.baseline, control=args.deadline_control)
                start = time.monotonic()
                try:
                    with fresh() as profile, observed(profile, row):
                        probe(profile, row, args.baseline)
                    assert time.monotonic()-start <= 240
                except Exception as error:
                    import traceback
                    row["error"] = type(error).__name__
                    print([(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)])
                    if len(row["passed"]) == 6:
                        row["passed"].pop()
                row["seconds"] = round(time.monotonic()-start, 3)
                if row["control"]:
                    row["safe_stop"] = row.get("safe_stop", False) and "error" not in row
                    total += int(row["safe_stop"])
                else:
                    total += len(row["passed"])
                print(json.dumps(row), file=log, flush=True)
                print(row, flush=True)
    raise SystemExit(int(total != (1 if args.deadline_control else 4 if args.baseline else 24)))


if __name__ == "__main__":
    main()
