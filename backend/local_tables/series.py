"""Bounded evidence for trends behind an aggregate and combined dimensions."""

from collections import defaultdict
from decimal import Decimal as D

from .reader import check
from .ranking import INLINE_ITEMS


class Series:
    def __init__(self):
        self.points = {}
        self.totals = defaultdict(lambda: defaultdict(lambda: D(0)))

    def add(self, dimension, group, date, metric, amount):
        if not group or not date:
            return
        key = (dimension, metric, group, date)
        value, count = self.points.get(key, (D(0), 0))
        self.points[key] = (value + amount, count + 1)
        self.totals[dimension, metric][group] += amount
        check(len(self.points) <= 200000, "groups")

    def panels(self, display):
        # Select only after aggregating all rows. Keep all tenth-place ties.
        selected = {}
        timelines = defaultdict(dict)
        axes = defaultdict(set)
        for key, totals in self.totals.items():
            order = sorted(totals, key=lambda g: (-totals[g], g))
            winners = [g for i, g in enumerate(order) if i < 10 or totals[g] == totals[order[9]]]
            # Permit broad item ties without increasing the maximum number
            # of timeline cells (40 groups × 240 periods) per metric.
            if key[0] == "item" and len(winners) > INLINE_ITEMS:
                # No arbitrary subset of tied trajectories. The independently
                # computed aggregate comparison remains available.
                continue
            check(key[0] == "item" or len(winners) <= 40, "groups")
            selected[key] = winners
        for (dim, metric, group, period), pt in self.points.items():
            axes[dim, metric].add(period)
            if group in selected.get((dim, metric), ()):
                timelines[dim, metric, group][period] = pt
        for (dim, metric), items in selected.items():
            axis = sorted(axes[dim, metric])
            if dim == "item" and len(axis) * len(items) > 40 * 240:
                continue
            check(len(axis) <= 240 and len(axis) * len(items) <= 40 * 240, "groups")
            for item in items:
                rows = []
                for period in axis:
                    v, n = timelines[dim, metric, item].get(period, (None, 0))
                    rows.append([period, display(v), n, display(v), None])
                by = {"market_quarter": "quarter", "mix": "category"}.get(dim, "month")
                yield dict(
                    metric=metric,
                    by=by,
                    series=dim,
                    label=item,
                    shown=len(items),
                    population=len(self.totals[dim, metric]),
                    rows=rows,
                    groups=len(rows),
                    value=display(self.totals[dim, metric][item]),
                )
