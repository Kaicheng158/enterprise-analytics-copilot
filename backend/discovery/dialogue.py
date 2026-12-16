"""Authenticated, per-conversation investigation with explicit corrections."""
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date
from threading import RLock
from time import monotonic

from .business import compact, continuation, explain, language, relative
from .comparison import Comparison, present
from .core import Stop, need
from .dialogue_v3 import InvestigationDialogue as SingleQuestion
from .intent import month, normalize, resolve
from .utterance import bind_utterance


class Totals:
    """Keep only the two verified monthly totals needed for a later split."""

    def __init__(self, source):
        self.source = source
        self.values = {}

    def identity(self):
        return self.source.identity()

    def read(self, name, split, catalog):
        matrix, receipt = self.source.read(name, split, catalog)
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
                fragment = continuation(text)
                if fragment:
                    need(saved is not None, "missing_context", "clarify")
                    self._guard(saved)
                    return self._continue(saved,*fragment)
                query, self._relative = language(text)
                return super().start(query)
            except Stop as exc:
                if exc.level == "clarify":
                    return dict(status="clarify",reason=exc.code,options=[],restate=True,
                                question="请确认完整指标、获准的统计群体和比较月份。")
                return dict(status=exc.level,reason=exc.code)

    def _ask(self, question, prior, scope, today, deadline, preference, comparison):
        self._source.values.clear()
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
                             preference or self._policy,preference,comparison,self._relative)
            if comparison and comparison.asks_why:
                expected = {"gt":1, "lt":-1}.get(comparison.operator,0)
                if comparison.earlier_first:
                    expected = -expected
                evidence = explain(self._source,self._catalog,saved,expected)
                if evidence["explanation"]["kind"] != "false_premise":
                    saved = replace(saved, drill=deepcopy(evidence))
                report["explanation"] = evidence["explanation"]
                if evidence["finding"] and not report["finding"]:
                    report["finding"] = evidence["finding"]
                    report["lines"].append(evidence["lines"][0])
            self._guard(saved)
            self._saved = saved
            return report
        finally:
            self._source.values.clear()

    def _continue(self, saved, action, value):
        if action=="why":
            report = explain(self._source,self._catalog,saved,value)
            self._guard(saved)
            if report["explanation"]["kind"] != "false_premise":
                saved = replace(saved, drill=report)
            self._saved = saved
            return deepcopy(report)
        fact = saved.report["measure"]
        event,*bases = fact["fields"]
        base = bases[0] if bases else None
        if action=="population":
            need(base is not None, "not_a_ratio","clarify")
            matches = {b for a,b in self._catalog.ratios if a==event and
                       value in map(normalize,self._terms[b])}
            need(len(matches)==1, "population","clarify")
            base, = matches
        if action=="unit":
            need(value or base is not None, "comparison_unit","clarify")
            earlier = bool(saved.plan and saved.plan.earlier_first)
            plan = Comparison(earlier,"gap",None,False,None)
            raw = deepcopy(saved.report)
            raw["lines"] = [line for line in raw["lines"] if "comparison" not in line]
            raw.pop("explanation",None)
            report = present(raw,plan,self._terms)
            if value:
                relative(report)
            drill = saved.drill
            if drill:
                drill = dict(drill,lines=[drill["lines"][0],*report["lines"]])
            self._guard(saved)
            self._saved = replace(saved,report=deepcopy(report),relative=value,plan=plan,drill=drill)
            return report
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
