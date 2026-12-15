"""Bounded server-side contrast search, with explicit scope and no model dispatch."""
import re
from fractions import Fraction
from itertools import permutations

from .core import Stop, need


def clarify(reason):
    return {"status": "clarify", "reason": reason}


def resolve(question, glossary, fields):
    """Support one explicit quoted focus. Do not infer a focus from partial matches."""
    need(isinstance(question, str) and 0 < len(question) <= 400, "intent", "clarify")
    quoted = re.findall("「([^「」]+)」", question)
    if not quoted and "「" not in question and "」" not in question:
        return None
    need(len(quoted) == question.count("「") == question.count("」") == 1,
         "which_metric", "clarify")
    choices = {name for name in glossary.get(quoted[0], ()) if name in fields}
    need(bool(choices), "unknown_metric", "clarify")
    need(len(choices) == 1, "which_metric", "clarify")
    return next(iter(choices))


def contrast(question, catalog, glossary, source, *, selector="forward"):
    """Called only for a server-selected opposing-trends intent and trusted glossary."""
    try:
        units = dict(catalog.units)
        fields = list(units)
        scope = source.identity()
        need(selector in ("prefix", "forward", "reverse"), "selector")
        need(catalog.required_mix is None and catalog.segments, "contrast_scope")
        need(2 <= len(fields) <= 3, "narrow", "clarify")
        need(len(catalog.periods) >= 2, "missing_period", "clarify")
        target = resolve(question, glossary, fields)
        if catalog.required:
            need(target in (None, catalog.required), "which_metric", "clarify")
            target = catalog.required
        if selector == "reverse":
            fields.reverse()
        if target:
            fields.sort(key=lambda name: name != target)
        selected = fields[:2] if selector == "prefix" else fields
        series, receipts = {}, {}
        for name in selected:
            need(source.identity() == scope, "authorization_changed")
            groups, receipt = source.read(name, False, catalog)
            need(source.identity() == scope, "authorization_changed")
            need(set(groups) == {""}, "coverage")
            values = groups[""]
            need(len(values) == len(catalog.periods), "missing_period", "clarify")
            need(isinstance(receipt, str) and re.fullmatch("[a-f0-9]{64}", receipt)
                 and receipt not in receipts.values(), "receipt")
            series[name] = tuple(map(Fraction, values[-2:]))
            receipts[name] = receipt

        def direction(name):
            before, after = series[name]
            return (after > before) - (after < before)

        def fact(name):
            before, after = series[name]
            verb = "上升" if direction(name) > 0 else "下降"
            return dict(metric=name, receipt=receipts[name],
                        text=f"{name} 从 {before} {verb}至 {after} {units[name]}。")

        periods = list(catalog.periods[-2:])
        for a, b in permutations(selected, 2):
            if target and target != a:
                continue
            if {direction(a), direction(b)} == {-1, 1}:
                result = dict(status="verified", periods=periods, facts=[fact(a), fact(b)],
                              summary=dict(sources=[receipts[a], receipts[b]],
                                           text="两项变化方向相反。建议按相同分组复核，不能由此推断因果关系。"))
                need(source.identity() == scope, "authorization_changed")
                return result
        need(len(selected) == len(fields), "narrow", "clarify")
        need(source.identity() == scope, "authorization_changed")
        return dict(status="no_match", periods=periods, target=target, checked=receipts,
                    text="在已核验的指标和最近两期内，没有符合要求的反向变化组合。")
    except Stop as exc:
        return dict(status=exc.level, reason=exc.code)
