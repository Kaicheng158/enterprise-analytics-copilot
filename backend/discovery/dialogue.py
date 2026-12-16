"""Authenticated, per-conversation investigation with explicit corrections."""
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date
from threading import RLock
from time import monotonic

from .business import compact, continuation, explain, language, relative
from .comparison import Comparison
from .contribution import contributions
from .reference import change_view, contextualize, earlier, interpret
from .core import Stop, need
from .dialogue_v3 import InvestigationDialogue as SingleQuestion
from .intent import month, normalize, resolve
from .utterance import bind_utterance


class Totals:
    """Capture aggregates for a single scoped turn, never across recomputations."""

    def __init__(self, source):
        self.source = source
        self.values = {}
        self.splits = {}

    def identity(self):
        return self.source.identity()

    def read(self, name, split, catalog):
        if split and name in self.splits:
            return self.splits[name]
        matrix, receipt = self.source.read(name, split, catalog)
        if split:
            self.splits[name] = (deepcopy(matrix), receipt)
        if not split and "" in matrix:
            self.values[name] = dict(zip(catalog.periods,matrix[""]))
        return matrix,receipt


@dataclass(frozen=True)
class Evidence:
    report: dict
    totals: dict
    scope: str
    date: date
    deadline: float
    policy: str
    preference: str | None
    plan: Comparison | None
    relative: bool
    splits: dict
    drill: dict | None = None


class InvestigationDialogue(SingleQuestion):
    """A new question supersedes prior context; a fragment may only narrow it."""

    def __init__(self, catalog, terms, source, business_date, *, policy="segment", clock=monotonic):
        super().__init__(catalog,terms,Totals(source),business_date,policy=policy,clock=clock)
        self._lock = RLock()
        self._saved = None
        self._relative = False

    def _guard(self, saved):
        need(self._date()==saved.date and self._clock()<saved.deadline, "context_expired")
        need(self._source.identity()==saved.scope, "authorization_changed")

    def start(self, question):
        with self._lock:
            saved, self._saved = self._saved, None
            self._pending = None
            self._relative = False
            try:
                text = compact(question)
                fragment = interpret(text) or continuation(text)
                if fragment:
                    need(saved is not None, "missing_context", "clarify")
                    self._guard(saved)
                    self._source.splits = dict(saved.splits)
                    try:
                        return self._continue(saved,*fragment)
                    finally:
                        self._source.splits = {}
                query, self._relative = language(text)
                return super().start(query)
            except Stop as exc:
                if exc.level == "clarify":
                    return dict(status="clarify",reason=exc.code,options=[],restate=True,
                                question="请确认完整指标、获准的统计群体和比较月份。")
                return dict(status=exc.level,reason=exc.code)

    def _ask(self, question, prior, scope, today, deadline, preference, comparison):
        self._source.values.clear()
        self._source.splits = {}
        try:
            report = super()._ask(question,prior,scope,today,deadline,preference,comparison)
            if report["status"]!="verified":
                return report
            if self._relative:
                need(comparison is not None, "relative_intent")
                relative(report)
                if comparison.asks_why:
                    report["lines"][0]["text"] += "这些数据不足以判断原因。"
            totals = {field:tuple(entries[p] for p in report["periods"])
                      for field,entries in self._source.values.items()}
            saved = Evidence(deepcopy(report),totals,scope,today,deadline,
                             preference or self._policy,preference,comparison,self._relative,dict(self._source.splits))
            if comparison and comparison.asks_why:
                expected = {"gt":1, "lt":-1}.get(comparison.operator,0)
                if comparison.earlier_first:
                    expected = -expected
                evidence = explain(self._source,self._catalog,saved,expected)
                if evidence["explanation"]["kind"] != "false_premise":
                    saved = replace(saved, drill=deepcopy(evidence),splits=dict(self._source.splits))
                report["explanation"] = evidence["explanation"]
                if evidence["finding"] and not report["finding"]:
                    report["finding"] = evidence["finding"]
                    report["lines"].append(evidence["lines"][0])
            self._guard(saved)
            self._saved = saved
            return report
        finally:
            self._source.values.clear()
            self._source.splits = {}

    def _continue(self, saved, action, value):
        if action in ("reason","predicate"):
            subject,value = value
            if subject:
                if subject.startswith("按时间"):
                    saved = change_view(saved,"view","chronological",self._terms)
                else:
                    saved = change_view(saved,"subject",subject,self._terms)
            if action=="reason":
                action = "why"
        if action in ("view","unit","anchor","subject","predicate"):
            updated = change_view(saved,action,value,self._terms)
            self._guard(updated)
            self._saved = updated
            return deepcopy(updated.report)
        if action=="parts":
            report = contributions(self._source,self._catalog,saved)
            self._guard(saved)
            self._saved = replace(saved,splits=dict(self._source.splits))
            return deepcopy(report)
        if action=="why":
            # Direction words inherit the previous question's subject. Only
            # the evidence engine compares in strictly chronological order.
            expected = -value if earlier(saved) else value
            report = explain(self._source,self._catalog,saved,expected)
            self._guard(saved)
            if report["explanation"]["kind"] != "false_premise":
                saved = replace(saved,drill=report,splits=dict(self._source.splits))
            result = contextualize(deepcopy(report),saved)
            self._saved = saved
            return result
        fact = saved.report["measure"]
        event,*bases = fact["fields"]
        base = bases[0] if bases else None
        if action=="population":
            need(base is not None, "not_a_ratio","clarify")
            matches = {b for a,b in self._catalog.ratios if a==event and
                       value in map(normalize,self._terms[b])}
            need(len(matches)==1, "population","clarify")
            base, = matches
        yearly = saved.report["periods"][0]==month(saved.date,13)
        if action=="window":
            yearly = value=="同比"
        metric = self._terms[event][0]+"次数"
        if base:
            metric = self._terms[base][0]+"中"+self._terms[event][0]+"比例"
        query = ("上月同比" if yearly else "上月环比")+metric
        query,_ = bind_utterance(query,self._terms,self._catalog)
        goal = resolve(query,self._catalog,self._terms,saved.date)
        need((goal.event,goal.population)==(event,base), "correction_scope")
        self._relative = saved.relative
        plan = saved.plan or Comparison(False,"gap",None,False,None)
        return self._ask(query,(),saved.scope,saved.date,saved.deadline,saved.preference,plan)
