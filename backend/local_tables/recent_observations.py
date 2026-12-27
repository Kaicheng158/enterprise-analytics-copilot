"""Bounded local statistics for the last two comparable product periods.

Keep only the last two calendar months in memory, even for unsorted input.
The worker writes paired totals, never a new copy of source records.
"""
from calendar import monthrange
from collections import defaultdict
from decimal import localcontext

# Separately limit the sparse daily change matrix, not the number of SKUs
# eligible for ordinary catalog ranking.
MAX_RECENT_CELLS = 62000


class Recent:
    def __init__(self):
        self.latest = 0
        self.groups = set()
        self.days = defaultdict(dict)
        self.cells = 0
        self.blocked = False

    def add(self, day, item, sales, units=None, profit=None):
        if self.blocked:
            return
        self.groups.add(item)
        if not item or item == "∅":
            self.blocked = True
            self.days.clear()
            return
        month = day.year * 12 + day.month
        if month < self.latest - 1:
            return
        if month > self.latest:
            self.latest = month
            for old in list(self.days):
                if old.year * 12 + old.month < month - 1:
                    self.cells -= len(self.days[old])
                    del self.days[old]
        bucket = self.days[day]
        if item not in bucket:
            self.cells += 1
            if self.cells > MAX_RECENT_CELLS:
                self.blocked = True
                self.days.clear()
                return
            bucket[item] = [1, sales, units, profit]
            return
        cell = bucket[item]
        cell[0] += 1
        for i, value in enumerate((sales, units, profit), 1):
            if cell[i] is not None:
                cell[i] = None if value is None else cell[i] + value

    def finish(self):
        if self.blocked or len(self.days) < 2:
            return None
        dates = sorted(self.days)
        a, b = dates[-2:]
        # A monthly observation is not evidence for every day of that month.
        at_close = all(d.day == monthrange(d.year, d.month)[1] for d in (a, b))
        if (len(dates) == 2 and b.year * 12 + b.month == a.year * 12 + a.month + 1
                and (a.day == b.day or at_close)):
            mode, size = "snapshot", 1
        elif len(dates) >= 14 and (b - dates[-14]).days == 13:
            mode, size = "fortnight", 7
        else:
            return None
        window = dates[-2*size:]
        names = self.days[window[0]].keys()
        if not all(self.days[d].keys() == names for d in window):
            return None
        metrics, pairs = {}, {}
        for pos, key in enumerate(("sales", "units", "profit"), 1):
            if any(self.days[d][name][pos] is None for d in window for name in names):
                continue
            entries = []
            daily = {}
            for name in sorted(names):
                values = [self.days[d][name][pos] for d in window]
                # Match the precision of business_pulse. Rounding a week and
                # its seven deltas separately can invalidate the equality check.
                with localcontext() as ctx:
                    ctx.prec = 320
                    pair = [sum(values[:size]), sum(values[size:])]
                    if size == 7:
                        daily[name] = [format(values[i+7] - values[i], "f") for i in range(7)]
                count = sum(self.days[d][name][0] for d in window)
                entries.append([name, count, *(format(x, "f") for x in pair)])
            metrics[key] = entries
            if daily:
                pairs[key] = daily
        return dict(mode=mode, dates=[d.isoformat() for d in window], metrics=metrics,
                    outside=len(self.groups - names), weekdays=pairs)
