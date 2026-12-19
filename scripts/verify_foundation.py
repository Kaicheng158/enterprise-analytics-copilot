"""F1 synthetic gates. One new 8836 instance per format. Never accept an existing profile."""
import argparse
import json
from pathlib import Path
import time
from uuid import uuid4


def upload(client, pid, rows, fmt, name, columns, status=201):
    from scripts.studio_restart_checks import Fixtures, data

    meta = Fixtures.metadata(filename=name+"."+fmt, name=name, columns=columns)
    return client.call("/product-api/v2/projects/"+pid+"/datasets", data["encode"](rows, fmt),
                       headers={"Content-Type": "application/octet-stream", "X-Dataset-Metadata": meta},
                       expected=(status,))


def mapping(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import Fixtures, Session, project, data, counts

    pid = project(owner, "Mapping")
    root = "/product-api/v2/projects/"+pid
    inspect = root+"/studio-inspect/"+fmt
    rows = [["Value", "月份", "城市"], ["11.00", "2024-01-01", "East"], ["12.50", "2024-02-01", "East"]]
    raw = data["encode"](rows, fmt)
    assert owner.call(root)["used_bytes"] == 0
    owner.call(inspect, raw, headers={"X-CSRF-Token": "wrong"}, expected=(401, 403))
    Session(Fixtures, "second@example.com").call(inspect, raw, expected=(404,))
    owner.call(inspect, b"\0\xff", expected=(422,))
    fields = owner.call(inspect, raw)["fields"]
    assert [f["role"] for f in fields] == ["", "date", ""] and not any(f["unit"] for f in fields)
    assert fields[-1]["sample"] == "East" and owner.call(root)["used_bytes"] == 0
    assert not owner.call(root+"/datasets")["revisions"]
    steps.append("inspect")
    columns = [dict(name="Value", kind="money", role="revenue", required=True, unit="CNY"),
               dict(name="月份", kind="date", role="date", required=True),
               dict(name="城市", kind="text", role="region", required=True)]
    for invalid in (dict(unit=None), dict(kind="text"), dict(role="region"), dict(role=None)):
        upload(owner, pid, rows, fmt, "Sales", [dict(columns[0], **invalid), *columns[1:]], 422)
    assert not owner.call(root+"/datasets")["revisions"]
    counts(profile, 0)
    steps.append("reject")
    item = upload(owner, pid, rows, fmt, "Sales", columns)
    body = dict(id=str(uuid4()), revision=item["dataset_revision_id"], question="销售趋势")
    report = owner.call(root+"/studio", body)
    source, = report["sources"]
    assert source["currency"] == "CNY" and source["regions"] == ["East"]
    assert source["totals"] == ["1100", "1250"] and len(source["receipts"]) == 2
    assert owner.call(root+"/studio/"+body["id"]) == report
    counts(profile, 1)
    steps.append("mapped")


def browser(profile, owner, fmt, steps):
    from scripts.studio_restart_checks import counts
    from scripts.studio_checks import chrome_journey

    chrome_journey(profile, fmt, steps, "studio-f1")
    counts(profile, 2)


def main():
    from scripts.studio_restart_checks import fresh, Web, Session, Fixtures
    from scripts import studio_state

    parser = argparse.ArgumentParser()
    modes = {"mapping": mapping, "browser": browser}
    parser.add_argument("gate", choices=modes)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions required")
    failed = False
    with args.out.open("x") as out:
        for fmt in ("csv", "xlsx"):
            start, steps = time.monotonic(), []
            row = dict(gate=args.gate, fmt=fmt, steps=steps)
            try:
                studio_state.free(8836)
                with fresh() as profile:
                    web = Web(profile.root)
                    try:
                        web.start()
                        modes[args.gate](profile, Session(Fixtures), fmt, steps)
                    finally:
                        web.stop()
            except Exception as error:
                import traceback
                failed = True
                row["error"] = type(error).__name__
                print([(Path(f.filename).name, f.lineno) for f in traceback.extract_tb(error.__traceback__)])
            row["seconds"] = round(time.monotonic()-start, 3)
            print(json.dumps(row), file=out, flush=True)
            print(row, flush=True)
    raise SystemExit(int(failed))


if __name__ == "__main__":
    main()
