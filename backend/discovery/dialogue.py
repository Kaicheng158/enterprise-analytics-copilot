"""Short-lived, server-owned clarification for one read-only investigation."""
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from secrets import token_hex
from threading import Lock
from time import monotonic

from .answer import answer
from .core import Stop, need
from .intent import normalize
from .utterance import bind_utterance


@dataclass(frozen=True)
class Pending:
    ticket: str
    question: str
    options: tuple[str, ...]
    reasons: tuple[str, ...]
    scope: str
    as_of: date
    deadline: float


class InvestigationDialogue:
    """One instance per authenticated conversation. Never accept a client snapshot."""

    def __init__(self, catalog, terms, source, business_date, *, policy="segment", clock=monotonic):
        self._catalog = deepcopy(catalog)
        self._terms = deepcopy(terms)
        self._source = source
        self._date = business_date
        self._policy = policy
        self._clock = clock
        self._lock = Lock()
        self._pending = None

    def start(self, question):
        with self._lock:
            self._pending = None
            try:
                scope = self._source.identity()
                question = bind_utterance(question, self._terms, self._catalog)
                return self._ask(question, (), scope, self._date(), self._clock() + 300)
            except Stop as exc:
                if exc.code == "unsupported":
                    return dict(status="clarify", reason=exc.code, restate=True, options=[],
                                question="有条件无法确认。请用目录中的事件、次数或比例及完整月比较期重新提问。")
                return dict(status=exc.level, reason=exc.code)

    def _ask(self, question, prior, scope, today, deadline):
        report = answer(question, self._catalog, self._terms, today, self._source,
                        policy=self._policy)
        need(self._source.identity() == scope, "authorization_changed")
        need(self._date() == today and self._clock() < deadline, "context_expired")
        if report["status"] != "clarify":
            return report
        reason = report["reason"]
        # A choice adds one missing constraint. Never silently discard an
        # explicit conflicting condition, change the goal or rerun a data gap.
        options = {"definition": ("次数", "占比"),
                   "time": ("上月环比", "上月同比"),
                   "population": tuple(report.get("options", ()))}.get(reason, ())
        if reason in prior or not options or len(prior) >= 3:
            return dict(report, options=[], restate=True)
        pending = Pending(token_hex(16), question, options, prior+(reason,), scope, today, deadline)
        self._pending = pending
        return dict(report, ticket=pending.ticket, options=list(options))

    def reply(self, ticket, choice):
        with self._lock:
            p = self._pending
            if p is None or type(ticket) is not str or p.ticket != ticket:
                return dict(status="abort", reason="stale_clarification")
            self._pending = None
            try:
                need(self._date() == p.as_of and self._clock() < p.deadline, "context_expired")
                need(self._source.identity() == p.scope, "authorization_changed")
                need(type(choice) is str and 0 < len(choice) <= 64, "invalid_choice")
                matched = [x for x in p.options if normalize(x) == normalize(choice)]
                need(len(matched) == 1, "invalid_choice")
                return self._ask(p.question+"，"+matched[0], p.reasons, p.scope, p.as_of, p.deadline)
            except Stop as exc:
                return dict(status=exc.level, reason=exc.code)
