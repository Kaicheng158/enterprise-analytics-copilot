"""SCL-02, GOV-02..04. Aggregate-only access to the synthetic gross sales source.

Open one source per rehearsal. The server supplies the Policy, authenticated
Grant and a shared capacity ledger. No path, DSN, SQL, date predicate or tenant
number comes from a request. Metrics are for the local verifier only.
"""

from collections import Counter
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic, time

from . import columnar as engine
from .enterprise_policy import Denied, Policy, Scope, _check, _encode


_SCOPES = {Scope(f"tenant-{t}", f"department-{d}", "fortnight"): (t, d)
           for t in (1, 2) for d in range(1, 5)}
# Only these audited fragments may be projected. Even users with drill rights
# cannot access raw fields, refunds, margin or per-product totals through here.
_METRICS = {"units": "sum(units), count(units), min(units)",
            "sales": "sum(sales), count(sales), min(sales)"}
_CAPACITY = BoundedSemaphore(4)


class Quota:
    """One process, per person across projects and per tenant across departments."""

    def __init__(self, *, tenant_rows, person_rows, parallelism=4):
        _check(all(type(n) is int and 0 < n <= 6_000_000 for n in (tenant_rows, person_rows)))
        _check(type(parallelism) is int and 1 <= parallelism <= 4)
        self._limits = tenant_rows, person_rows, parallelism
        self._tenants, self._people = Counter(), Counter()
        self._running = self.peak = 0
        self._lock = Lock()

    @contextmanager
    def reserve(self, actor, rows):
        tenant = actor.scope.tenant
        person = (tenant, actor.person)
        org, user, limit = self._limits
        with self._lock:
            if (type(rows) is not int or rows <= 0 or self._running >= limit
                    or rows + self._tenants[tenant] > org or rows + self._people[person] > user
                    or not _CAPACITY.acquire(blocking=False)):
                raise engine.Rejected("budget")
            self._tenants[tenant] += rows
            self._people[person] += rows
            self._running += 1
            self.peak = max(self.peak, self._running)
        try:
            yield
        finally:
            with self._lock:
                self._running -= 1
                _CAPACITY.release()


def _plan(stats, metrics, tenant, department):
    report = json.loads(stats.read_text())
    scan = report
    while scan["children"]:
        _check(len(scan["children"]) == 1)
        scan = scan["children"][0]
    info = scan["extra_info"]
    _check(info.get("Function") == "READ_PARQUET")
    _check(set(info["Projections"]) == {"line_id", *metrics})
    _check({f"tenant={tenant}", f"dept={department}"} <= set(info["Filters"]))
    _check(report["system_peak_temp_dir_size"] == 0)
    return dict(projected=info["Projections"], scanned=scan["operator_rows_scanned"],
                matched=scan["operator_cardinality"], peakBufferBytes=report["system_peak_buffer_memory"],
                readBytes=report["total_bytes_read"], spillBytes=report["system_peak_temp_dir_size"])


def _aggregate(db, path, profile, tenant, department, metrics):
    query = ("SELECT count(*), count(DISTINCT line_id), " +
             ", ".join(_METRICS[k] for k in metrics) +
             " FROM read_parquet(?) WHERE tenant=? AND dept=? AND sold_day BETWEEN 0 AND 13")
    db.execute("SET allowed_paths=?", [[str(path), str(profile)]])
    db.execute("SET enable_external_access=false")
    db.execute("SET profiling_output=?", [str(profile)])
    db.execute("SET enable_profiling='json'")
    [(count, unique, *sums)] = db.execute(query, [str(path), tenant, department]).fetchall()
    _check(count >= 3 and unique == count)
    result = {"currency": "AUD"}
    for i, metric in enumerate(metrics):
        total, present, smallest = sums[3*i:3*i+3]
        _check(count == present and smallest >= 0 and type(total) is int)
        result[metric] = total
    stats = _plan(profile, metrics, tenant, department)
    _check(stats["matched"] == count)
    return result, stats


@contextmanager
def _watch(db, cancelled):
    # The second check also covers cancellation between final DB read and release.
    deadline = monotonic() + 10
    done = Event()

    def check():
        if cancelled is not None and cancelled.is_set():
            raise engine.Rejected("cancelled")
        if monotonic() >= deadline:
            raise engine.Rejected("timeout")

    def poll():
        while not done.wait(0.025):
            try:
                check()
            except engine.Rejected:
                db.interrupt()

    worker = Thread(target=poll, daemon=True)
    worker.start()
    try:
        check()
        yield
    finally:
        done.set()
        worker.join()
        check()


@contextmanager
def sales_reports(policy, fixture, quota, *, measurements=None, clock=time):
    """Return request(actor, scope, op, *, fields=None, cancelled=None).

    The service owns the generated source and independent query connections.
    Join requests before leaving the context. Keep measurements server-side.
    All monetary results are gross AUD cents for days 0..13 of the fixture.
    """
    import duckdb

    _check(type(policy) is Policy and type(fixture) is engine.Fixture and type(quota) is Quota)
    _check(measurements is None or type(measurements) is list)
    with TemporaryDirectory(prefix="eac-summary-") as temp:
        path = Path(temp, "facts.parquet")
        with engine._open() as db:
            db.execute(f"COPY ({engine._facts(fixture)}) TO ? "
                       "(FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 8192)", [str(path)])
            _check(0 < path.stat().st_size <= 128*1024**2)
            _check(db.execute("SELECT num_rows FROM parquet_file_metadata(?)",
                              [str(path)]).fetchone() == (fixture.rows,))
        with path.open("rb") as stream:
            revision = file_digest(stream, "sha256").hexdigest()
        active = True

        def request(actor, scope, op, *, fields=None, cancelled=None):
            def authorize():
                policy._authorize(actor, scope, op)
                _check(active and scope in _SCOPES and op in ("diagnose", "report", "alert"))
                _check(actor.until is None or clock() < actor.until)
                _check(type(cancelled) in (Event, type(None)))
                if cancelled is not None and cancelled.is_set():
                    raise engine.Rejected("cancelled")

            failure = "denied"
            try:
                with ExitStack() as lease:
                    with policy._lock:
                        authorize()
                        _, columns = policy._projection(actor, op, fields)
                        metrics = tuple(k for k in columns if k != "currency")
                        _check("currency" in columns and metrics and set(metrics) <= _METRICS.keys())
                        tenant, department = _SCOPES[scope]
                        lease.enter_context(quota.reserve(actor, fixture.rows))
                    start = monotonic()
                    with TemporaryDirectory(dir=temp) as work, engine._open() as db:
                        with policy._lock:
                            authorize()
                        with _watch(db, cancelled):
                            result, stats = _aggregate(db, path, Path(work, "profile.json"),
                                                       tenant, department, metrics)
                    size = len(_encode(result))
                    _check(size <= 128)
                    stats.update(returnedBytes=size, elapsedMs=round((monotonic()-start)*1000, 2))
                    with policy._lock:
                        authorize()
                        evidence = dict(source=revision, plan="gross-fortnight-v1",
                                        fields=list(columns), rows=1, returnedBytes=size,
                                        result_ref=policy._sign("summary", [revision, asdict(scope), result]))
                        policy._log(actor, scope, op, True, evidence, outcome="ok")
                        if measurements is not None:
                            measurements.append(stats)
                        return result
            except engine.Rejected as exc:
                failure = str(exc) if str(exc) in ("budget", "timeout", "cancelled") else "unavailable"
            except Denied:
                pass
            except (duckdb.Error, OSError, KeyError, TypeError, ValueError):
                failure = "unavailable"
            with policy._lock:
                policy._log(actor, scope, op, False, {}, outcome=failure)
            raise Denied("enterprise_denied") from None

        try:
            yield request
        finally:
            with policy._lock:
                active = False
    _check(not Path(temp).exists())
