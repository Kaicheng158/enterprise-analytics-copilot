"""Resolve method requirements against forecast goals before running any tool."""

import re

from .outlook import annual_inputs, requested_models
from .region_scope import unsafe_legacy
from .reader import Stop, check

FORECAST = re.compile(r"\b(?:forecasts?|forecasting|projections?|predictions?|predict)\b|预测|预估", re.I)
YEAR = re.compile(r"(?<!\d)[12]\d{3}(?!\d)")
METHOD = re.compile(
    r"\b(?:methods?|algorithms?|models?|supervised|regressions?|estimators?|baseline|learning)\b"
    r"|方法|算法|模型|回归|监督学习|基线", re.I)
REFERENCE = re.compile(
    r"(?:\b(?:this|that|the|its|previous|first|second|third|each|both|all)\s+"
    r"(?:(?:previous|first|second|third|of the)\s+)?(?:forecast|projection|prediction)s?\b"
    r"|(?:该|本次|此|这个|上述|前述|全部|所有|上个)预测)", re.I)
TARGET = re.compile(r"#(\d+)|第([一二三\d]+)(?:项|个预测)|\b(first|second|third) (?:forecast|projection)\b",re.I)
REPLACE = re.compile(r"^(?:instead[ ,]+|replace (?:it|that) with |改为|换成|改用)\s*", re.I)
CANCEL = re.compile(
    r"(?:do not|don't|never|cancel|skip|remove|stop)\s+(?:generate |make |run |produce )?"
    r"(?:(?:this|that|the) )?forecast\b|(?:取消|不要|停止)(?:做|生成)?(?:这个|该|本次)?预测", re.I)
NEGATIVE = re.compile(
    r"(?:do not use|don't use|never use|avoid|exclude|without)\s+"
    r"(prophet|s?arima|supervised(?: learning)?(?: (?:models?|algorithms?|methods?))?)"
    r"|(?:不用|不要使用|禁止使用|不使用)(prophet|s?arima|监督学习(?:模型|算法|方法)?)", re.I)


DIRECTIVE = re.compile(
    r"^(?:(?:please|then|also)\s+)*(?:it\s+(?:must|should|shall|has to|needs to|can only|is to)\b|"
    r"(?:based on|rely on|according to|by means of|using|use|apply|train|fit)\b|"
    r"(?:请|再)?(?:基于|采用|使用|改用))", re.I)


FORECAST_POLICY = "complete-clauses-v1"


def needs_review(context):
    """Old mixed reports can contain an unattached method and a default forecast."""
    root = context.get("brief") or context
    if unsafe_legacy(root):
        return True
    sections = root.get("sections", ())
    return (root.get("forecast_policy") != FORECAST_POLICY and None in sections
            and any(s and s.get("topic") in ("outlook", "forecast") for s in sections))


def history_view(report):
    """Read-only projection, used only after signature and ownership verification."""
    if not needs_review(report.get("context", {})):
        return report

    ctx = report["context"]
    scope = unsafe_legacy(ctx.get("brief") or ctx)

    def review(text):
        return dict(text=text, report=None, extra=None, missing=["scope" if scope else "review"])

    if report["topic"] == "brief":
        sections = [review(s["text"]) if scope or (s["report"] or {}).get("topic") in ("outlook", "forecast")
                    else s for s in report["sections"]]
    elif scope or report["topic"] in ("outlook", "forecast"):
        sections = [review("Forecast / 预测")]
    else:
        return report
    return dict(topic="brief", sections=sections, rows=report["rows"], context={})


def goal(text):
    if not FORECAST.search(text) or CANCEL.search(text) or REFERENCE.search(text):
        return False
    # Without a horizon, only a complete short-form objective is a new goal.
    return bool(YEAR.search(text) or re.fullmatch(
        r"(?:(?:show|compare|sales|gmv|the)\s+)*(?:forecast|predictions?)|(?:销售额?|交易额)?预测"
        r"|forecast (?:gmv|sales|revenue)|预测(?:gmv|交易额|销售额)",
        text, re.I))


def requirement(text):
    """Recognize references. Unparsed clauses are handled by coverage, not names."""
    return bool(REFERENCE.search(text) or CANCEL.search(text) or REPLACE.match(text)
                or DIRECTIVE.search(text) or METHOD.search(text))


def references(text, goals):
    """Resolve explicit ordinals first. A vague pronoun cannot select among peers."""
    targets = []
    words = {"first":1,"second":2,"third":3,"一":1,"二":2,"三":3}
    for m in TARGET.finditer(text.casefold()):
        key = next(x for x in m.groups() if x)
        n = int(key) if key.isdecimal() else words.get(key,0)
        if m[1] or (m[2] and m[0].endswith("项")):
            index = n-1
        else:
            index = goals[n-1] if 0 < n <= len(goals) else -1
        if index not in goals:
            return []
        targets.append(index)
    if targets:
        return sorted(set(targets))
    if len(goals)==1 or re.search(r"\b(?:both|all|each) forecasts?\b|(?:所有|全部)预测",text,re.I):
        return goals
    return []


def bind(clauses, independent):
    anchors = [i for i,c in enumerate(clauses) if goal(c)]
    if not anchors:
        # A cancelled objective still owns a result slot. It cannot be
        # interpreted as an instruction to cancel unrelated calculations.
        anchors = [i for i,c in enumerate(clauses) if CANCEL.search(c)]
        if not anchors:
            return clauses, {}
    # A mention of a year is not evidence for a second independent
    # forecast. Reuse the executor's full grammar before permitting peers.
    closed = set()
    for i in anchors:
        try:
            annual_inputs(clauses[i].casefold())
            closed.add(i)
        except Stop as exc:
            if str(exc) != "clarify":
                raise
    restated = {i for i in anchors if i not in closed and any(
        YEAR.findall(clauses[i]) == YEAR.findall(clauses[j])[-2:] for j in closed)}
    anchors = [i for i in anchors if i not in restated]
    modifiers = set(restated)
    for i, text in enumerate(clauses):
        if i in anchors or i in modifiers:
            continue
        # An unparsed fragment might be a mandatory prerequisite. No model
        # vocabulary can prove that it is safe to execute a default forecast.
        if independent(text):
            continue
        check(not re.search(
            r"\b(?:all|both|every|each) (?:questions?|tasks?|items?|results?)\b"
            r"|(?:所有|全部|每个)(?:问题|任务|结果)", text, re.I), "clarify")
        if re.match(r"^(?:only\b|exclude\b|without\b|except\b|不要|排除|仅看|只看)", text, re.I):
            check(requirement(text) or NEGATIVE.fullmatch(text), "clarify")
        # A residual order instruction must never be consumed by the
        # forecast compiler, even if its operand is absent from the source.
        from .exclusion import ORDERS
        check(not ORDERS.search(text), "clarify")
        modifiers.add(i)
    kept = [i for i in range(len(clauses)) if i not in modifiers]
    tasks = [clauses[i] for i in kept]
    goals = [kept.index(i) for i in anchors]
    specs = {i:dict(base=tasks[i], constraints=[]) for i in goals}
    for i in sorted(modifiers):
        text = clauses[i]
        owners = references(text, goals)
        for owner in owners or goals:
            specs[owner]["constraints"].append(text)
            if not owners:
                specs[owner]["ambiguous"] = True
    return tasks, specs


def method(text):
    # Strip only validated reference syntax. Every remaining qualifier is mandatory.
    text = text.casefold().strip(" .。")
    text = re.sub(r"^(?:请|please\s+|then\s+)", "", text)
    text = re.sub(r"(?:for |对|为)?(?:#\d+|第[一二三\d]+项)", " ", text)
    text = REFERENCE.sub(" @ ", text)
    text = re.sub(r"\bfor\s+(?:it\b|@)|(?:对|为)\s*@|^@\s*|^it\s+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,，")
    neg = NEGATIVE.fullmatch(text)
    if neg:
        excluded = (neg[1] or neg[2]).casefold()
        return "traditional" if excluded.startswith(("supervised","监督")) else "neutral"
    if re.fullmatch(r"(?:use (?:the )?default methods?|使用默认方法)",text):
        return "traditional"
    rest, supervised = requested_models(text)
    check(supervised and not re.sub(r"\b(?:compare|and|the|must|exactly)\b|必须|对比|[\s,，。]", "", rest),
          "clarify")
    return "supervised"


def unresolved_suffix(base):
    """Withhold a locally qualified objective without weakening shared filters."""
    split = re.search(r"\s+(?:using|with|via)\s+|[，,]?\s*(?:仅|只)?(?:使用|采用)", base, re.I)
    if not split:
        return False
    try:
        annual_inputs(base.casefold())
    except Stop as exc:
        if str(exc) != "clarify":
            raise
        try:
            annual_inputs(base[:split.start()].casefold())
        except Stop as prefix_error:
            if str(prefix_error) != "clarify":
                raise
            return False
        return True
    return False


def compile_goal(spec):
    """Return a checked request or a local gap. Never downgrade to another tool."""
    base = spec["base"]
    constraints = spec["constraints"]
    title = " · ".join([base,*constraints])
    check(len(title) <= 240, "clarify")
    if spec.get("ambiguous"):
        return title, None, "method_target"
    if CANCEL.search(base) or any(CANCEL.search(c) for c in constraints):
        return title, None, "cancelled"
    if unresolved_suffix(base):
        return title, None, "method"
    try:
        _, learned = requested_models(base.casefold())
        policies = {method(c) for c in constraints}
        if learned:
            policies.add("supervised")
        check(not {"supervised","traditional"} <= policies, "clarify")
        query = base
        if "supervised" in policies and not learned:
            check(YEAR.search(base), "clarify")
            query += " compare three supervised models"
        return title, query, ""
    except Stop as error:
        if str(error) != "clarify":
            raise
        return title, None, "method"


# Replacement needs stronger evidence than withholding: a complete method
# slot with no trailing geography, time window, filter or second directive.
LABEL = r"[a-z][a-z0-9]*(?:[-_][a-z0-9]+)*"
METHOD_SLOT = re.compile(
    rf"(?:the )?(?:(?:sole|only|permitted|allowed|required|approved) )*"
    rf"(?:technique|approach|procedure|method|algorithm|model) (?:is|must be) {LABEL}"
    rf"|(?:use|apply|fit) (?P<bare>{LABEL}) for (?:this forecast|that forecast|it)"
    rf"|(?:use|compare|try|fit)\s+(?:(?:at least )?(?:\d+|one|two|three|four|five) )?"
    rf"supervised(?: learning)? (?:models?|algorithms?|methods?)(?: for (?:this forecast|it))?"
    rf"|(?:唯一|允许|限定|指定|获准|可用|的)*(?:方法|技术|模型|算法|方案)(?:是|为){LABEL}"
    r"|(?:使用|采用)[一二三四五\d]+种监督学习(?:模型|方法|算法)", re.I)


def revision_label(result, word):
    """A bare name can be a source value. Never discard that potential filter."""
    word = word.casefold()
    return (any(str(x[1]).casefold() == word for x in result.get("cells", ()))
            or any(str(row[0]).casefold() == word for panel in result.get("panels", ())
                   for row in panel["rows"]))


def revise(spec, text, result):
    replace = REPLACE.match(text)
    constraints = list(spec["constraints"])
    if replace:
        # Replacement is limited to standalone method constraints. It must
        # never erase a date, a geography, a filter or an unknown condition.
        for old in constraints:
            try:
                method(old)
            except Stop:
                slot = METHOD_SLOT.fullmatch(
                    re.sub(r"^(?:请)?(?:该|此|本次|这个)预测(?:必须)?", "", old.strip()))
                check(slot and not (slot["bare"] and revision_label(result, slot["bare"])), "clarify")
        constraints = []
        text = text[replace.end():]
    check(not spec.get("ambiguous") or replace, "clarify")
    return dict(base=spec["base"],constraints=[*constraints,text])
