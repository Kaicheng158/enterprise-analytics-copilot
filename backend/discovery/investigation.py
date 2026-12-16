"""Evidence-directed probes. No external dispatch or acceptance-key inputs."""
from fractions import Fraction
import re

from .core import Stop, need
from .intent import resolve
from .mix import decomposition


class Investigation:
    def __init__(self, source, catalog, periods, scope):
        self.source = source
        self.catalog = catalog
        self.scope = scope
        self.indices = tuple(catalog.periods.index(p) for p in periods)
        self.probes = set()
        self.totals = {}
        self.receipts = set()

    def guard(self):
        need(self.source.identity() == self.scope, "authorization_changed")

    def read(self, name, split=False):
        self.guard()
        key = name, split
        need(name in dict(self.catalog.units) and len(self.probes) < 4 and key not in self.probes,
             "probe_scope")
        need(not split or (self.catalog.segments and name in self.totals), "split_scope")
        self.probes.add(key)
        matrix, receipt = self.source.read(name, split, self.catalog)
        self.guard()
        need(type(receipt) is str and re.fullmatch("[0-9a-f]{64}", receipt)
             and receipt not in self.receipts, "receipt")
        self.receipts.add(receipt)
        if split:
            need(2 <= len(matrix) <= 8, "group_coverage", "clarify")
            need(all(re.fullmatch(r"g_[a-z0-9_]{1,32}", k) for k in matrix), "segment")
        else:
            need(set(matrix) == {""}, "coverage")
        result = {}
        for label, values in matrix.items():
            need(len(values) == len(self.catalog.periods), "missing_period", "clarify")
            pair = tuple(values[i] for i in self.indices)
            need(all(type(v) in (int, Fraction) and v >= 0 and v.denominator == 1
                     for v in pair), "invalid_count")
            result[label] = tuple(map(Fraction, pair))
        if not split:
            self.totals[name] = result[""]
            return result[""], receipt
        need(tuple(map(sum, zip(*result.values()))) == self.totals[name], "split_total")
        return result, receipt

    def follow(self, goal, policy):
        if not self.catalog.segments:
            return None
        a, ref = self.read(goal.event, True)
        refs = [ref]
        shifts = {k:y-x for k,(x,y) in a.items()}
        if goal.population:
            b, ref = self.read(goal.population, True)
            refs.append(ref)
            need(set(a) == set(b), "group_alignment")
            need(all(x > 0 for pair in b.values() for x in pair), "group_base", "clarify")
            need(all(v <= n for k in a for v,n in zip(a[k], b[k])), "invalid_rate")
            shifts = {k:y/b[k][1] - x/b[k][0] for k,(x,y) in a.items()}
            if self.catalog.allow_mix and (policy == "composition" or min(shifts.values()) >= 0):
                _, detail = decomposition(a,b)
                return dict(kind="composition", within=detail["within"], shift=detail["composition"],
                            reversal=detail["reversal"], citations=refs)
        group = min(shifts, key=lambda k:(shifts[k],k))
        if shifts[group] >= 0:
            return None
        return dict(kind="segment", group=group, delta=str(shifts[group]), citations=refs)

    def run(self, goal, policy):
        refs, fields = [], [goal.event]
        if goal.population:
            base, ref = self.read(goal.population)
            need(min(base) > 0, "zero_base", "clarify")
            refs.append(ref)
            fields.append(goal.population)
        amounts, ref = self.read(goal.event)
        refs.append(ref)
        unit = dict(self.catalog.units)[goal.event]
        if goal.population:
            need(all(x <= n for x,n in zip(amounts,base)), "invalid_rate")
            amounts = tuple(x/n for x,n in zip(amounts,base))
            unit = "share"
        old, new = amounts
        measure = dict(fields=fields, unit=unit, before=str(old), after=str(new),
                       delta=str(new-old), citations=refs)
        finding = self.follow(goal,policy) if new < old and policy != "literal" else None
        self.guard()
        return dict(status="verified", periods=list(goal.periods), measure=measure, finding=finding)


def investigate(question, catalog, terms, as_of, source, *, policy="segment"):
    try:
        need(policy in ("literal", "segment", "composition"), "policy")
        scope = source.identity()
        goal = resolve(question, catalog, terms, as_of, literal=policy == "literal")
        if goal.population and policy == "composition":
            need(catalog.allow_mix, "mix_scope")
        return Investigation(source, catalog, goal.periods, scope).run(goal, policy)
    except Stop as exc:
        return dict(status=exc.level, reason=exc.code)
