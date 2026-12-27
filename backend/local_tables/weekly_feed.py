"""Fixed synthetic, read-only PG17 source for the disposable Monday rehearsal."""

from datetime import date, timedelta

import psycopg

from . import weekly, weekly_store

PRODUCTS = ("Cloud Tote", "Day Pack", "City Sling")


class FeedError(Exception):
    """Only a public failure category may reach the monitor."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _samples(today):
    # Cover five prior weeks and the next five preview Mondays. Every amount is
    # an integer number of AUD cents. Sales are before settled refunds.
    monday = today - timedelta(days=today.weekday())
    for offset in range(-35, 35):
        day = monday + timedelta(days=offset)
        packs = 8 if day.isocalendar().week % 2 == 0 else 12
        yield day, "Cloud Tote", 20, 35000, 2000, 36000, "AUD"
        yield day, "Day Pack", packs, 2000 * packs, 0, 1100 * packs, "AUD"
        yield day, "City Sling", 5, 10000, 0, 5500, "AUD"


def provision(conn):
    """Only the disposable bootstrap owner calls this after creating studio_runtime."""
    # Keep the source outside schemas given CRUD privileges by the Studio bootstrap.
    conn.execute("CREATE SCHEMA eac_weekly_demo")
    conn.execute("REVOKE ALL ON SCHEMA eac_weekly_demo FROM PUBLIC")
    conn.execute("""
        CREATE TABLE eac_weekly_demo.daily (
            business_day date NOT NULL, product text NOT NULL,
            units integer NOT NULL CHECK (units >= 0),
            sales_cents integer NOT NULL CHECK (sales_cents >= 0),
            refund_cents integer NOT NULL CHECK (refund_cents >= 0),
            cost_cents integer NOT NULL,
            currency text NOT NULL CHECK (currency = 'AUD'),
            PRIMARY KEY (business_day, product)
        )
    """)
    conn.execute("REVOKE ALL ON eac_weekly_demo.daily FROM PUBLIC")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO eac_weekly_demo.daily VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        _samples(date.today()))
    conn.execute("CREATE ROLE eac_weekly_read NOLOGIN NOINHERIT")
    conn.execute("GRANT USAGE ON SCHEMA eac_weekly_demo TO eac_weekly_read")
    conn.execute("""
        GRANT SELECT (business_day, product, units, sales_cents, refund_cents, cost_cents, currency)
        ON eac_weekly_demo.daily TO eac_weekly_read
    """)
    conn.execute("GRANT eac_weekly_read TO studio_runtime WITH INHERIT FALSE, SET TRUE")


# Calendar window and columns are fixed. PostgreSQL filters and totals before
# any result leaves the source. Limit to the expected groups plus one sentinel.
_TOTALS = """
    SELECT product, business_day >= %s AS current_week, max(business_day),
           count(*), count(DISTINCT business_day),
           bool_and(currency IS NOT DISTINCT FROM 'AUD' AND units >= 0
                    AND sales_cents >= 0 AND refund_cents >= 0 AND cost_cents IS NOT NULL),
           sum(units), sum(sales_cents),
           sum(sales_cents) - sum(refund_cents) - sum(cost_cents)
    FROM eac_weekly_demo.daily
    WHERE business_day BETWEEN %s AND %s
    GROUP BY product, current_week
    LIMIT %s
"""


def _report(rows, end, *, tracked=()):
    if not rows or all(r[2] < end for r in rows):
        raise FeedError("stale")
    groups = {}
    for product, current, last, count, days, valid, units, sales, amount in rows:
        if (product not in PRODUCTS or type(current) is not bool or (product, current) in groups
                or last != end - timedelta(days=0 if current else 7)
                or count != 7 or days != 7 or valid is not True
                or any(type(n) is not int for n in (units, sales, amount))):
            raise FeedError("incomplete")
        groups[product, current] = dict(units=units, sales=sales, contribution=amount)
    if len(groups) != len(PRODUCTS) * 2:
        raise FeedError("incomplete")

    def totals(current):
        period = [groups[p, current] for p in PRODUCTS]
        return dict(units=sum(w["units"] for w in period),
                    sales=weekly.display(sum(w["sales"] for w in period)),
                    contribution=weekly.display(sum(w["contribution"] for w in period)))

    # This feed has no restock deadline. All findings have equal urgency.
    findings = []
    for name in PRODUCTS:
        current = groups[name, True]
        rank = 1 + sum(groups[p, True]["units"] > current["units"] for p in PRODUCTS)
        signal = weekly.candidate(rank, groups[name, False], current)
        if signal:
            kind, impact = signal
            findings.append(dict(product=name, kind=kind, impact=weekly.display(impact),
                                 units=current["units"], contribution=weekly.display(current["contribution"])))
    findings.sort(key=lambda f: (-weekly.cents(f["impact"]), f["product"]))
    result = dict(start=(end - timedelta(days=13)).isoformat(), end=end.isoformat(),
                rule=weekly.RULE, currency="AUD", prior=totals(False), current=totals(True),
                findings=findings[:3])
    if tracked:
        # Selected products may leave the top three. Reuse this same verified
        # query, never infer from the absence of a finding or read a second time.
        def point(name, current):
            w = groups[name, current]
            return dict(units=w["units"], contribution=weekly.display(w["contribution"]))

        result["reviewEvidence"] = {name: (point(name, False), point(name, True))
                                     for name in PRODUCTS if name in tracked}
    return result


def fetch(profile, end, *, tracked=()):
    """Read the two complete weeks ending on the caller's authorized local Sunday."""
    if type(end) is not date or end.weekday() != 6 or end.year < 1901:
        raise FeedError("incomplete")
    try:
        if not weekly_store.rehearsal(profile.root):
            raise FeedError("unavailable")
        with profile.connections() as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL ROLE eac_weekly_read")
            conn.execute("SET LOCAL search_path = pg_catalog")
            conn.execute("SET LOCAL statement_timeout = '2s'")
            rows = conn.execute(_TOTALS, (end - timedelta(days=6), end - timedelta(days=13),
                                          end, 2 * len(PRODUCTS) + 1)).fetchall()
    except (psycopg.Error, ValueError, OSError):
        raise FeedError("unavailable") from None
    return _report(rows, end, tracked=tracked)
