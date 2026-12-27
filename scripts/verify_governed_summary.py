"""Verify the synthetic aggregate-only gateway with a shared read-only fact file."""

from concurrent.futures import ThreadPoolExecutor
import json
import resource
from secrets import token_bytes
import sys
from threading import Barrier
from time import monotonic

from backend.local_tables.columnar import Fixture, Grant as SourceScope
from backend.local_tables.enterprise_policy import Grant, Policy, Scope
from backend.local_tables.governed_summary import Quota, sales_reports
from scripts.verify_columnar import check, reference, verify_files, verify_parquet


def batch(skew):
    fixture = Fixture(1_000_000, 48, skew)
    keys = [(1, 1), (2 if skew else 1, 2), (2, 1), (2, 4)]
    actors, expected = [], []
    for i, (tenant, department) in enumerate(keys):
        cols = [None, ("currency", "units"), ("currency", "sales"), None][i]
        scope = Scope(f"tenant-{tenant}", f"department-{department}", "fortnight")
        actors.append(Grant(f"viewer-{i}", scope, "executive", columns=cols))
        rows = reference(fixture, SourceScope(tenant, department, 1))
        want = {"currency": "AUD", "units": sum(r[3] for r in rows), "sales": sum(r[4] for r in rows)}
        expected.append({k: want[k] for k in cols or want})
    quota = Quota(tenant_rows=3_000_000, person_rows=1_000_000)
    policy = Policy(actors, token_bytes(32), now=1)
    barrier = Barrier(4, timeout=10)
    metrics = []
    started = monotonic()
    with sales_reports(policy, fixture, quota, measurements=metrics) as request:
        def run(actor):
            barrier.wait()
            return request(actor, actor.scope, "report")

        converted = monotonic()
        with ThreadPoolExecutor(max_workers=4) as pool:
            actual = list(pool.map(run, actors))
        finished = monotonic()
    check(actual, expected)
    check(len(metrics), 4)
    check(quota.peak, 4)
    check([x["spillBytes"] for x in metrics], [0]*4)
    check([x["outcome"] for x in policy.audit], ["ok"]*4)
    check(len({x["source"] for x in policy.audit}), 1)
    check(policy.verify_audit(policy.audit, head=policy.audit_head), True)
    return dict(skew=skew, width=fixture.width, sourceRows=fixture.rows, passed=len(actual),
                concurrency=quota.peak, preparationMs=round(1000*(converted-started), 2),
                batchMs=round(1000*(finished-converted), 2), cleaned=True, metrics=metrics,
                processPeakRSSBytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss *
                (1 if sys.platform == "darwin" else 1024))


def main():
    import duckdb

    print(json.dumps(dict(version=duckdb.__version__, weekly=verify_files(),
                          small=verify_parquet(Fixture(672))["groupsChecked"])), flush=True)
    for skew in (False, True):
        print(json.dumps(batch(skew)), flush=True)


if __name__ == "__main__":
    main()
