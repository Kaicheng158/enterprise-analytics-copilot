"""SCL-02/03 isolated source execution. No upload path, DSN or caller-provided SQL.

The only allowed source is a deterministic synthetic two-week gross ledger.
Keys are local to each tenant and department. All monetary inputs are integer
AUD cents. This development adapter is not wired to HTTP endpoints.
"""

from dataclasses import dataclass
import json
from threading import Lock


class Rejected(Exception):
    """Only a fixed reason code may leave this adapter."""


def _require(condition, reason):
    if not condition:
        raise Rejected(reason)


@dataclass(frozen=True)
class Grant:
    tenant: int
    department: int
    version: int

    def check(self, authorized):
        _require(all(type(v) is int for v in (self.tenant, self.department, self.version))
                 and 1 <= self.tenant <= 2 and 1 <= self.department <= 4
                 and self.version > 0 and authorized(self) is True, "denied")


@dataclass(frozen=True)
class Fixture:
    rows: int = 1344
    width: int = 12
    skew: bool = False

    def __post_init__(self):
        _require(type(self.rows) is int and 672 <= self.rows <= 1_000_000
                 and type(self.width) is int and self.width in (12, 48)
                 and type(self.skew) is bool, "size")


class Budget:
    """Atomic source-line leases within one process. No refund after work starts."""

    def __init__(self, rows):
        _require(type(rows) is int and 0 < rows <= 6_000_000, "budget")
        self._lock = Lock()
        self.remaining = rows

    def reserve(self, fixture, grant, authorized):
        _require(type(fixture) is Fixture and type(grant) is Grant, "denied")
        grant.check(authorized)
        with self._lock:
            _require(fixture.rows <= self.remaining, "budget")
            self.remaining -= fixture.rows


# Six SKUs, two tenants, four departments. Repeat every 672 rows. Order the
# physical rows by scope so Parquet statistics can skip unrelated row groups.
# One in ten cycles falls outside the requested dates (days 0..13).
def _facts(fixture):
    cycles = fixture.rows // 672
    dept = "CASE WHEN block < 4 THEN 1 ELSE block-3 END" if fixture.skew else "1+mod(block,4)"
    pad = ", ".join(f"mod(i+{j},97) AS pad{j}" for j in range(fixture.width - 9))
    return f"""
        WITH sequence_rows AS (
            SELECT CASE WHEN x < {cycles * 672}
                        THEN floor(x/{cycles}.0)::integer + mod(x,{cycles})*672
                        ELSE x END AS i
            FROM generate_series(0,{fixture.rows - 1}) AS gen(x)
        ), indexed AS (
            SELECT i, mod(floor(i/84.0)::integer,8) AS block,
                   floor(i/672.0)::integer AS cycle, mod(i,14) AS day_index,
                   1+mod(floor(i/14.0)::integer,6) AS sku
            FROM sequence_rows
        ), scoped AS (
            SELECT *, 1+floor(block/4.0)::integer AS tenant, {dept} AS dept,
                   1+day_index+sku AS units
            FROM indexed
        )
        SELECT tenant, dept, cycle*336+mod(i,84)
               {"+84*block" if fixture.skew else ""} AS line_id,
               day_index + CASE WHEN mod(cycle,10)=9 THEN 14 ELSE 0 END AS sold_day,
               sku, units, units*(2000+tenant*100+dept*10+sku) AS sales,
               units*(1200+sku*200) AS cost,
               CASE WHEN mod(day_index,5)=0 THEN 150 ELSE 0 END AS settled, {pad}
        FROM scoped
    """


_DIMENSION = """
    SELECT t AS tenant, d AS dept, s AS sku, 100*t+10*d+s AS product
    FROM generate_series(1,2) AS tenants(t)
    CROSS JOIN generate_series(1,4) AS departments(d)
    CROSS JOIN generate_series(1,6) AS products(s)
"""
_CREDITS = """
    SELECT tenant, dept, line_id, sold_day, part, part*50 AS cents
    FROM facts CROSS JOIN (VALUES (1),(2)) AS parts(part)
    WHERE settled>0
"""

# Scope *each* input before reducing it. A full join preserves orphan refunds
# for validation. Multiple credits for one line must not multiply sales or cost.
_TOTALS = """
    WITH lines AS (
        SELECT line_id, count(*) AS copies, min(sold_day) AS sold_day, min(sku) AS sku,
               min(units) AS units, min(sales) AS sales, min(cost) AS cost, min(settled) AS settled
        FROM facts WHERE tenant=? AND dept=? AND sold_day BETWEEN 0 AND 13
        GROUP BY line_id
    ), products AS (
        SELECT sku, count(*) AS matches, min(product) AS product
        FROM dimension WHERE tenant=? AND dept=? GROUP BY sku
    ), paid AS (
        SELECT line_id, sum(cents) AS refund, min(sold_day) AS paid_day,
               count(*)=count(DISTINCT part) AND count(*)=count(cents)
               AND min(cents)>=0 AND min(sold_day)=max(sold_day) AS reconciled
        FROM credits WHERE tenant=? AND dept=? AND sold_day BETWEEN 0 AND 13
        GROUP BY line_id
    )
    SELECT product, CASE WHEN sold_day<7 THEN 0 ELSE 1 END AS week_index, count(*),
           sum(units), sum(sales), sum(coalesce(refund,0)), sum(cost),
           sum(sales-coalesce(refund,0)-cost),
           bool_and(coalesce(lines.line_id IS NOT NULL AND copies=1 AND matches=1
                    AND units>=0 AND sales>=0 AND cost IS NOT NULL
                    AND settled=coalesce(refund,0)
                    AND (paid.line_id IS NULL OR (paid_day=sold_day AND reconciled)), false))
    FROM lines FULL OUTER JOIN paid USING (line_id)
    LEFT JOIN products ON products.sku=lines.sku
    GROUP BY 1,2 ORDER BY 1,2 LIMIT 13
"""


def _validated(rows, grant):
    _require(len(rows) == 12 and all(row[-1] is True for row in rows), "reconcile")
    totals = []
    for index, row in enumerate(rows):
        sku = index // 2 + 1
        _require(row[:2] == (grant.tenant*100 + grant.department*10 + sku, index % 2)
                 and all(v is not None and int(v) == v for v in row[:-1]), "reconcile")
        totals.append(tuple(map(int, row[:-1])))
    _require(len(json.dumps(totals)) <= 8192, "output")
    return totals


def postgres(profile, fixture, grant, authorized, budget):
    """Read-only PG17 synthetic source smoke test, never a Studio user database."""
    import psycopg
    from .weekly_store import disposable

    _require(type(fixture) is Fixture and fixture.rows <= 100_000 and disposable(profile.root), "source")
    budget.reserve(fixture, grant, authorized)
    sql = (f"WITH facts AS ({_facts(fixture)}), dimension AS ({_DIMENSION}), "
           f"credits AS ({_CREDITS}), " + _TOTALS.strip().removeprefix("WITH ")).replace("?", "%s")
    try:
        with profile.connections() as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL ROLE eac_weekly_read")
            conn.execute("SET LOCAL search_path = pg_catalog")
            conn.execute("SET LOCAL statement_timeout = '5s'")
            conn.execute("SET LOCAL work_mem = '16MB'")
            _require(conn.info.server_version // 10000 == 17 and conn.execute(
                "SELECT current_user, current_setting('transaction_read_only')"
            ).fetchone() == ("eac_weekly_read", "on"), "source")
            grant.check(authorized)
            totals = _validated(conn.execute(sql, (grant.tenant, grant.department)*3).fetchall(), grant)
    except psycopg.Error:
        raise Rejected("source") from None
    grant.check(authorized)
    return totals


def _open():
    import duckdb  # optional, not part of Studio or the PostgreSQL adapter

    db = duckdb.connect(config={"threads": 1, "memory_limit": "192MiB",
                                "max_temp_directory_size": "0B",
                                "autoinstall_known_extensions": False,
                                "autoload_known_extensions": False})
    db.execute("LOAD parquet")
    return db


def _write(fixture, paths):
    files = []
    with _open() as db:
        for name, sql, path in zip(("facts", "dimension", "credits"),
                                   (_facts(fixture), _DIMENSION, _CREDITS), paths, strict=True):
            db.execute(f"COPY ({sql}) TO ? (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 8192)", [str(path)])
            size = path.stat().st_size
            _require(0 < size <= 128 * 1024**2, "size")
            rows, groups = db.execute(
                "SELECT num_rows, num_row_groups FROM parquet_file_metadata(?)", [str(path)]
            ).fetchone()
            files.append(dict(source=name, rows=rows, rowGroups=groups, bytes=size))
            if name == "facts":
                _require(rows == fixture.rows, "size")
                db.execute("SET VARIABLE fact_path = ?", [str(path)])
                db.execute("CREATE VIEW facts AS FROM read_parquet(getvariable('fact_path'))")
    return files


def _metrics(profile):
    """Collect scan evidence without returning paths, query text or source values."""
    nodes, scans = [profile], []
    while nodes:
        node = nodes.pop()
        nodes.extend(node.get("children", ()))
        info = node["extra_info"]
        if info.get("Function") != "READ_PARQUET":
            continue
        cols, filters = info["Projections"], info.get("Filters", [])
        _require("tenant=" in str(filters) and "dept=" in str(filters)
                 and "pad" not in str(cols), "pushdown")
        scans.append(dict(columns=cols, filters=filters, scanned=node["operator_rows_scanned"],
                          matched=node["operator_cardinality"]))
    _require(len(scans) == 3, "pushdown")
    return dict(scans=scans, bytesRead=profile["total_bytes_read"], cpuS=profile["cpu_time"],
                peakBufferBytes=profile["system_peak_buffer_memory"],
                peakSpillBytes=profile["system_peak_temp_dir_size"])


def _execute(db, paths, stats, grant):
    from threading import Timer
    from time import monotonic

    sql = ("WITH facts AS (FROM read_parquet(?)), dimension AS (FROM read_parquet(?)), "
           "credits AS (FROM read_parquet(?)), " + _TOTALS.strip().removeprefix("WITH "))
    deadline = monotonic() + 10
    cancel = Timer(10, db.interrupt)
    cancel.start()
    try:
        params = [*map(str, paths)] + [grant.tenant, grant.department] * 3
        result = db.execute(sql, params)
        totals = _validated(result.fetchall(), grant)
        _require(monotonic() < deadline, "timeout")
        return totals, _metrics(json.loads(stats.read_text()))
    finally:
        cancel.cancel()
        cancel.join()


def parquet(fixture, grant, authorized, budget, *, runs=1):
    """Generate private data once, then run bounded aggregate-only queries.

    No parquet file or SQL is accepted from callers. The read connection can
    only open the generated files and its private profile. No spill permitted.
    """
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from time import perf_counter
    import duckdb

    _require(type(runs) is int and 1 <= runs <= 6, "budget")
    budget.reserve(fixture, grant, authorized)
    measurements = []
    try:
        with TemporaryDirectory(prefix="eac-columnar-") as root:
            paths = [Path(root, name+".parquet") for name in ("facts", "dimension", "credits")]
            stats = Path(root, "profile.json")
            start = perf_counter()
            files = _write(fixture, paths)
            conversion = round(1000 * (perf_counter()-start), 2)
            with _open() as db:
                db.execute("SET allowed_paths=?", [list(map(str, [*paths, stats]))])
                db.execute("SET enable_external_access=false")
                db.execute("SET profiling_output=?", [str(stats)])
                db.execute("SET enable_profiling='json'")
                for i in range(runs):
                    if i:
                        budget.reserve(fixture, grant, authorized)
                    grant.check(authorized)
                    start = perf_counter()
                    totals, metrics = _execute(db, paths, stats, grant)
                    metrics.update(elapsedMs=round(1000*(perf_counter()-start), 2),
                                   returnedBytes=len(json.dumps(totals)), totals=totals)
                    grant.check(authorized)
                    measurements.append(metrics)
        _require(not Path(root).exists(), "cleanup")
    except duckdb.InterruptException:
        raise Rejected("timeout") from None
    except (duckdb.Error, OSError):
        raise Rejected("source") from None
    grant.check(authorized)
    return dict(version=duckdb.__version__, files=files, conversionMs=conversion,
                measurements=measurements, cleaned=True)
