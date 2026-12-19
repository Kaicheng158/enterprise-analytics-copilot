"""One order per row. Never join an unvalidated pair or trust saved totals."""
from datetime import date
from decimal import Decimal
import re

from fastapi import HTTPException

from .brief import BriefService, require
from .brief_policy import Scope
from .studio import Series


def check(condition, reason):
    if not condition:
        raise HTTPException(422, reason)


def inspect_side(table, role, today):
    by_role = {c.role: i for i, c in enumerate(table.columns)}
    check(len(table.columns) == 3 and set(by_role) == {"order_id", "date", role}, "side")
    check(0 < len(table.rows) <= 200, "capacity")
    key, day, amount = (by_role[k] for k in ("order_id", "date", role))
    cells = {}
    periods = set()
    for row in table.rows:
        code, stamp, raw = (row[i].value for i in (key, day, amount))
        check(code and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", code), "key")
        check(code not in cells, "duplicate")
        check(stamp and date.fromisoformat(stamp) < today.replace(day=1), "period")
        periods.add(stamp[:7])
        check(raw and re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,2})?", raw), "precision")
        cells[code] = (stamp, int(Decimal(raw)*100), row[amount].location.row)
    check(len(periods) == 1, "period")
    period, = periods
    return cells, period


class Side(Series):
    def __init__(self, ds, user, project, revision, role):
        self.role = role
        BriefService.__init__(self, ds, user, project, revision)

    def resolve_scope(self, dataset, today):
        check(len(dataset.tables) == 1, "side")
        table, = dataset.tables
        self.entries, self.period = inspect_side(table, self.role, today)
        columns = {c.role: c for c in table.columns}
        self.region = columns["order_id"].name
        value = columns[self.role]
        return Scope(columns["date"].name, value.name, value.unit, (self.period,), (), ())

    def authorize(self):
        require(self.analysis.binding_context(self.binding) == self.ctx)

    def verify(self, execution, result):
        tool, source, hashes = self.verified_aggregate(execution, result)
        s, rev = self.scope, self.revision
        require(source.columns == (s.period, self.region, s.measure)
                and source.row_start == 2 and source.row_end == len(self.entries)+1
                and tool.scanned_rows == tool.matched_rows == len(tool.rows) == len(self.entries))
        seen = set()
        for row in tool.rows:
            stamp, code = row.dimensions
            amount, = row.measures
            key = code.result.value
            require(stamp.key == s.period and code.key == self.region and amount.key == "amount"
                    and stamp.result.kind == "date" and code.result.kind == "text"
                    and amount.result.kind == "decimal" and amount.result.unit == s.currency
                    and key in self.entries and key not in seen)
            day, cents, _ = self.entries[key]
            require(stamp.result.value == day and Decimal(amount.result.value) == Decimal(cents)/100)
            seen.add(key)
        return dict(id=str(rev.dataset_revision_id), asset=str(rev.asset_id),
                    filename=rev.original_filename, name=rev.dataset_name, role=self.role,
                    version=rev.revision_number, currency=s.currency, period=self.period,
                    source=rev.source_sha256, normalized=rev.normalized_sha256,
                    receipts=hashes, task=str(execution.execution_id))


def align(a, b):
    check(a.revision.asset_id != b.revision.asset_id, "distinct")
    check(a.period == b.period, "period")
    check(a.scope.currency == b.scope.currency, "currency")


def reconcile(left, right):
    rows = []
    counts = dict(equal=0, changed=0, orders=0, settlements=0)
    subtotal = dict.fromkeys(counts, 0)
    for key in sorted(left.keys() | right.keys()):
        a, b = left.get(key), right.get(key)
        status = ("settlements" if a is None else "orders" if b is None else
                  "equal" if a[1] == b[1] else "changed")
        delta = (b[1] if b else 0) - (a[1] if a else 0)
        def entry(value):
            return dict(day=value[0], cents=str(value[1]), line=value[2]) if value else None
        rows.append(dict(key=key, due=entry(a), paid=entry(b), delta=str(delta), status=status))
        counts[status] += 1
        subtotal[status] += delta
    due, paid = (sum(v[1] for v in side.values()) for side in (left, right))
    require(sum(subtotal.values()) == paid-due and sum(counts.values()) == len(rows))
    return dict(rows=rows, counts=counts, parts={k: str(v) for k, v in subtotal.items()},
                due=str(due), paid=str(paid), delta=str(paid-due))
