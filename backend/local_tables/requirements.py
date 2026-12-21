"""Resolve method requirements against forecast goals before running any tool."""

import re

from .outlook import requested_models
from .reader import Stop, check

FORECAST = re.compile(r"\b(?:forecasts?|forecasting|projections?|predictions?|predict)\b|预测|预估", re.I)
YEAR = re.compile(r"(?<!\d)[12]\d{3}(?!\d)")
METHOD = re.compile(
    r"\b(?:methods?|algorithms?|models?|supervised|regressions?|estimators?|baseline|"
    r"prophet|arima|sarima|lstm|xgboost|neural|learning|random forest|nearest neighbou?rs?)\b"
    r"|方法|算法|模型|回归|监督学习|神经网络|基线|随机森林|近邻", re.I)
INSTRUCTION = re.compile(
    r"(?:\b(?:use|apply|fit|using|train|require|requires|must|avoid|omit|only|"
    r"do not|don't|never|instead|with)\b|使用|用|采用|训练|改为|换成|需要|必须|禁止|不要|仅用)", re.I)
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


def goal(text):
    if not FORECAST.search(text):
        return False
    if CANCEL.search(text):
        return False
    if YEAR.search(text) and not REFERENCE.search(text):
        return True
    return not (METHOD.search(text) or INSTRUCTION.search(text) or REFERENCE.search(text)
                or CANCEL.search(text))


def requirement(text):
    if goal(text):
        return False
    return bool(DIRECTIVE.search(text) or METHOD.search(text) or REFERENCE.search(text) or CANCEL.search(text)
                or INSTRUCTION.search(text) and re.search(
                    r"\b(?:it|use|apply|fit|train|using|with|must|require)\b|采用|使用|改为|换成|改用|预测|用", text,re.I))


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


def bind(clauses):
    anchors = [i for i,c in enumerate(clauses) if goal(c)]
    if not anchors:
        return clauses, {}
    # A dated directive can restate an existing horizon. It must not
    # create a second objective and leave the first one unconstrained.
    restated = {i for i in anchors if DIRECTIVE.search(clauses[i]) and any(
        j != i and not DIRECTIVE.search(clauses[j]) and
        YEAR.findall(clauses[i]) == YEAR.findall(clauses[j]) for j in anchors)}
    anchors = [i for i in anchors if i not in restated]
    modifiers = restated | {i for i,c in enumerate(clauses) if i not in anchors and requirement(c)}
    for i in modifiers:
        check(not re.search(r"\b(?:all|both|every|each) (?:questions?|tasks?|items?|results?)\b"
                            r"|(?:所有|全部|每个)(?:问题|任务|结果)", clauses[i], re.I), "clarify")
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


def revise(spec, text):
    replace = REPLACE.match(text)
    constraints = list(spec["constraints"])
    if replace:
        # Replacement is limited to standalone method constraints. It must
        # never erase a date, a geography, a filter or an unknown condition.
        for old in constraints:
            try:
                method(old)
            except Stop:
                check(re.fullmatch(
                    r"(?:use|compare|try|fit)\s+(?:(?:at least )?(?:\d+|one|two|three|four|five) )?"
                    r"(?:supervised(?: learning)? (?:models?|algorithms?|methods?)|prophet|arima|sarima|"
                    r"xgboost|lstm)(?: for (?:this forecast|it))?"
                    r"|(?:使用|采用)(?:[一二三四五\d]+种监督学习(?:模型|方法|算法)|prophet|arima)",
                    re.sub(r"^(?:请)?(?:该|此|本次|这个)预测(?:必须)?", "", old.strip()),re.I), "clarify")
        constraints = []
        text = text[replace.end():]
    check(not spec.get("ambiguous") or replace, "clarify")
    return dict(base=spec["base"],constraints=[*constraints,text])
