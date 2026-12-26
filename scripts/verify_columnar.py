"""Development probes for SCL-01..03. No HTTP, external services, or uploaded data."""

import json
from time import perf_counter

from backend.local_tables import columnar as engine


def reference(fixture, grant):
    """Independent full census in cents, weighted by complete repetitions of each slot."""
    cycles, remainder = divmod(fixture.rows, 672)
    products = {}
    for slot in range(672):
        block, local = divmod(slot, 84)
        tenant, dept = divmod(block, 4)
        tenant += 1
        dept = 1 if fixture.skew and tenant == 1 else dept + 1
        if (tenant, dept) != (grant.tenant, grant.department):
            continue
        sku, day = divmod(local, 14)
        sku += 1
        product = tenant*100 + dept*10 + sku
        # Every tenth repetition belongs to a different fortnight.
        count = cycles + (slot < remainder)
        count -= count // 10
        units = 1 + day + sku
        sales = units * (2000 + product)
        refund = 150 if day in (0, 5, 10) else 0
        cost = units * (1200 + 200*sku)
        key = product, day//7
        record = products.setdefault(key, [0]*6)
        for i, value in enumerate((1, units, sales, refund, cost, sales-refund-cost)):
            record[i] += count * value
    return [key + tuple(values) for key, values in sorted(products.items())]


def check(totals, expected):
    if totals != expected:
        raise RuntimeError("reconciliation failed")


def verify_pg(profile):
    fixture = engine.Fixture()
    grants = (engine.Grant(1, 1, 1), engine.Grant(2, 1, 1), engine.Grant(1, 2, 1))
    budget = engine.Budget(fixture.rows * len(grants))
    elapsed = []
    for grant in grants:
        started = perf_counter()
        totals = engine.postgres(profile, fixture, grant, grants.__contains__, budget)
        elapsed.append(round((perf_counter()-started)*1000, 2))
        check(totals, reference(fixture, grant))
    return dict(adapter="PG17 synthetic CTE", sourceRows=fixture.rows, scopes=len(grants),
                groupsPerQuery=12, readOnly=True, elapsedMs=elapsed)


def verify_files():
    """Reconcile an 84-day-record slice through both unchanged weekly readers."""
    import csv
    from datetime import date, timedelta
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from backend.local_tables import weekly
    from scripts.verify_table_brief import workbook

    rows = [weekly.HEADERS]
    for sku in range(1, 7):
        for day in range(14):
            units = 1+day+sku
            rows.append([str(len(rows)), (date(2026, 1, 5)+timedelta(days=day)).isoformat(),
                         "SKU"+str(110+sku), units, weekly.display(units*(2110+sku)),
                         "1.50" if day % 5 == 0 else "0.00",
                         weekly.display(units*(1200+200*sku)), "AUD", "2026-01-20T00:00"])
    grant = engine.Grant(1, 1, 1)
    fixture = engine.Fixture(672)
    expected = reference(fixture, grant)
    measurements = []
    with TemporaryDirectory(prefix="eac-columnar-files-") as root:
        for filetype in ("csv", "xlsx"):
            path = Path(root, "weekly."+filetype)
            if filetype == "csv":
                with path.open("w", newline="") as f:
                    csv.writer(f).writerows(rows)
            else:
                workbook(path, [rows])
            start = perf_counter()
            result = weekly.diagnose(path, "check", basis="gross", zone="UTC", asOf="2026-01-19T00:00")
            elapsed = round(1000*(perf_counter()-start), 2)
            actual = [(int(item["product"][3:]), i, week["days"], week["units"],
                       *(weekly.cents(week[k], signed=True) for k in ("sales", "refund", "cost", "contribution")))
                      for item in result["items"] for i, week in enumerate(item["weeks"])]
            check(actual, expected)
            measurements.append(dict(format=filetype, rows=len(rows)-1, groups=len(actual),
                                     bytes=path.stat().st_size, elapsedMs=elapsed))
    check(not Path(root).exists(), True)
    return measurements


def verify_parquet(fixture, runs=1):
    from statistics import median
    grant = engine.Grant(1, 1, 1)
    expected = reference(fixture, grant)
    report = engine.parquet(fixture, grant, grant.__eq__, engine.Budget(fixture.rows * runs), runs=runs)
    measurements = report.pop("measurements")
    for sample in measurements:
        check(sample.pop("totals"), expected)
    fields = ("elapsedMs", "cpuS", "bytesRead", "peakBufferBytes", "peakSpillBytes", "returnedBytes")
    report.update(**{key: [m[key] for m in measurements] for key in fields})
    report.update(sourceRows=fixture.rows, width=fixture.width, skew=fixture.skew, parallelism=1,
                  initialScans=measurements[0]["scans"], osCache="unknown",
                  medianMs=round(median(report["elapsedMs"]), 3), matchedRows=sum(row[2] for row in expected),
                  groupsChecked=len(expected)*runs, contributionCents=sum(row[-1] for row in expected))
    return report


def main():
    from argparse import ArgumentParser
    import resource
    import sys
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=1344)
    parser.add_argument("--width", type=int, default=12, choices=(12, 48))
    parser.add_argument("--skew", action="store_true")
    parser.add_argument("--runs", type=int, choices=range(1, 7), default=6)
    args = parser.parse_args()
    fixture = engine.Fixture(args.rows, args.width, args.skew)
    print(json.dumps(dict(weekly=verify_files())), flush=True)
    print(json.dumps(dict(small=verify_parquet(engine.Fixture(672)))), flush=True)
    report = verify_parquet(fixture, args.runs)
    report["processPeakRSSBytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
