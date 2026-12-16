"""Bounded Chinese metric resolution over a trusted monthly event catalog."""
from dataclasses import dataclass
from datetime import date
import re
import unicodedata

from .core import Catalog, need


@dataclass(frozen=True)
class Goal:
    event: str
    population: str | None
    periods: tuple[str, str]


def normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def matches(text, terms, available):
    return {name for name in available if any(normalize(t) in text for t in terms[name])}


def month(as_of, back):
    year, index = divmod(as_of.year * 12 + as_of.month - 1 - back, 12)
    return date(year, index + 1, 1).isoformat()


def window(text, as_of, periods):
    # Partial periods require a different, aligned exposure contract.
    need(not re.search(r"本月|这个月|当月|截至今天|月初至今|月内至今", text),
         "incomplete", "clarify")
    need(not re.search(r"\d{4}年|\d+月|季度|财年|工作日|自然日|滚动|近\d+天|前年|上上月|上周|今年|本周|上季度|上半年|下半年|[0-9]{4}-[0-9]{1,2}", text),
         "time", "clarify")
    need(re.search(r"上(?:个)?(?:完整)?月", text), "time", "clarify")
    prior = bool(re.search(r"环比|再?前一?个?月|前月", text))
    annual = bool(re.search(r"同比|去年同期|上年同期", text))
    need(prior != annual, "time", "clarify")
    selected = (month(as_of, 13 if annual else 2), month(as_of, 1))
    need(all(p in periods for p in selected), "missing_period", "clarify")
    return selected


def resolve(question, catalog: Catalog, terms, as_of: date, *, literal=False):
    """Resolve one event total or one approved part-to-whole rate."""
    need(type(question) is str and 0 < len(question.strip()) <= 400, "goal", "clarify")
    need(type(as_of) is date and as_of.year >= 3, "calendar")
    units = dict(catalog.units)
    need(set(terms) == set(units) and all(
        type(names) in (tuple, list) and 0 < len(names) <= 16 and
        all(type(t) is str and 0 < len(t.strip()) <= 48 and t.isprintable() for t in names)
        for names in terms.values()), "glossary")
    need(catalog.required_mix is None and all(u in ("number","count") for u in units.values()),
         "count_catalog")
    text = normalize(question)
    need(not re.search(r"不看|别看|不要|排除|忽略|而非|改看|除了|去掉|仅看|只看|筛选|不含|剔除|分地区|限定|其中仅|按地区|按区域|来自|只算|不包括|不统计|仅限|分别|不要算", text),
         "goal", "clarify")
    # A removed rate permission must not promote its old population to an event.
    event_fields = {a for a,_ in catalog.ratios} or set(units)
    bases = set(units) - event_fields
    need(all(b in bases for _,b in catalog.ratios), "overlapping_roles")
    events = matches(text, terms, event_fields)
    need(len(events) == 1, "goal", "clarify")
    event, = events
    need(catalog.required in (None,event), "goal", "clarify")
    need(not re.search(r"去重|人均|平均|均值|中位|累计|增长率|增幅|百分位", text),
         "definition", "clarify")
    rate = bool(re.search(r"占比|比例|比率|成功率", text))
    total = bool(re.search(r"总量|次数|总数", text))
    if not literal:
        rate |= bool(re.search(r"每(?:百|100)个|概率|机会|几率|更(?:加)?(?:容易|难)|可能性", text))
        total |= bool(re.search(r"总共|一共|合计|几次|多少次", text))
    need(rate != total, "definition", "clarify")
    mentioned = matches(text, terms, bases)
    population = None
    if rate:
        allowed = {b for a,b in catalog.ratios if a == event}
        need(mentioned <= allowed, "population", "clarify")
        # An explicit but unrecognized population cannot fall back to a default.
        if re.search(r"每(?:百|100)个|当中|里", text):
            need(mentioned, "population", "clarify")
        choices = mentioned or allowed
        need(len(choices) == 1, "population", "clarify")
        population, = choices
    else:
        need(not mentioned, "population", "clarify")
    return Goal(event, population, window(text, as_of, catalog.periods))
