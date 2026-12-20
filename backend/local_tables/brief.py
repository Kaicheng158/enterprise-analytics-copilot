"""Bounded investigation of independent objectives on one authorized revision."""

import re

from . import operations, paragraph
from .investigation import investigate
from .objectives import compositional, diagnostic
from .plan import answer
from .reader import Stop, check

MAX_TEXT = 2880
NUMBER = re.compile(r"^(?:\(?(\d{1,2})[.)、．）]|第(\d{1,2})[项题][：:])\s*")
REFERENCE = re.compile(r"^(?:#(\d+)|第(\d+)[项题]|(?:item|question)\s+(\d+))[\s：:,，]+(.+)$", re.I)
BREAK = re.compile(r"[;\n；。?？]+|(?:(?<!\d)|(?<=\d{4}))\.(?=\s|$)|\s+(?=\d{1,2}[.、)]\s)")
SHARED = re.compile(
    r"\b(?:excluding|except|same|these|those|their|above|only|throughout|across all questions)\b"
    r"|只看|仅限|只限|仅看|上述|这些|同一|排除|其中|所有问题|以下|[：:]",
    re.I,
)
INTRO = re.compile(
    r"^(?:(?:please|also|then|show|analyze|analyse|investigate|review|evaluate|examine|the)\s+"
    r"|请|再|帮我|分析|研究|调查|评估|展示|查看|接着|最后|然后)+", re.I
)


HEADING = re.compile(
    r"^(?:(?:business|key|main|research|analysis|project)\s+)?"
    r"(?:questions?|tasks?|objectives?|goals?|requirements?|instructions?|deliverables?)"
    r"\s*[:：]\s*|^(?:业务|核心|分析)?(?:问题|任务|目标|要求)\s*[:：]\s*", re.I
)


def objective(text):
    # Strip only presentation verbs. Never consume unknown qualifiers or filter values.
    text = INTRO.sub("", text).strip()
    return text


def supplement(result, report):
    """Seek one complementary grain, only when the input supports it."""
    ctx = report["context"]
    if ctx.get("restricted") or ctx.get("change") or ctx.get("grouped"):
        return None
    present = {(p["metric"], p["by"]) for p in report["panels"]}
    available = {(p["metric"], p["by"]) for p in result["panels"]}
    choices = (
        ("sales", "profit", "profit_delta", "bridge", "profit bridge"),
        ("profiles", "people", "per_buyer", "frequency", "order frequency"),
        ("profiles", "people", "people", "age_segment", "age and loyalty"),
        ("seasonality", "storage", "storage", "season_market", "seasons by market"),
        ("service", "mean_delivery", "balanced", "carrier", "carrier scorecard"),
    )
    for topic, trigger, measure, grain, query in choices:
        probe = (measure, grain)
        if (report["topic"] == topic and any(m == trigger for m, _ in present)
                and probe in available and probe not in present):
            try:
                extra = answer(result, query)
            except Stop:
                continue
            if any((p["metric"], p["by"]) == probe for p in extra["panels"]):
                return dict(text=query, report=extra)
    return None


def section(result, title, previous=()):
    query = objective(title)
    if paragraph.needs_results(query):
        # No portfolio-wide recommendation when a prerequisite is missing or restricted.
        if not previous or any(not s["report"] or s["missing"] or
                               s["report"]["context"].get("restricted") for s in previous):
            return dict(text=title, report=None, missing=["dependency"], extra=None)
        action = section(result, "recommendations")
        if action["report"]:
            grains = {p["by"] for s in previous for p in s["report"]["panels"]}
            related = [p for p in action["report"]["panels"] if p["by"] in grains]
            if not related:
                return dict(text=title, report=None, missing=["dependency"], extra=None)
            action["report"]["panels"] = related
            action["report"]["context"]["depends_on"] = list(range(1, len(previous)+1))
        return dict(action, text=title)
    missing = []
    # Explicitly separate questions with a known missing measure from related evidence.
    if re.search(r"距离|\bdistance\b", query, re.I):
        missing.append("distance")
    if re.search(r"利润影响|impact on profit", query, re.I):
        missing.append("realized_profit")
    try:
        check(query, "clarify")
        binding = compositional(result, query)
        if binding:
            r, second = binding
            if second:
                return dict(text=title, report=r, missing=missing, extra=second)
        else:
            r = answer(result, query)
        # Broad domain selection must not substitute for a requested component.
        metrics = {p["metric"] for p in r["panels"]}
        for term, required in (
            (r"折扣|discount", {"discount_pct"}),
            (r"周转|turnover", {"turnover"}),
            (r"时效|duration", {"duration"}),
            (r"延误|delays?", {"delay"}),
            (r"复购|repeat", {"repeat"}),
            (r"销量|件数|quantity|units", {"units", "observed_units", "orders"}),
        ):
            if re.search(term, query, re.I):
                check(metrics & required, "clarify")
        if (r["topic"] == "seasonality" and not re.search(r"市场|markets?", query, re.I)
                and any(p["by"] == "season" for p in r["panels"])):
            # Bind the main comparison to seasons, then verify it within markets.
            r = dict(r, panels=[p for p in r["panels"] if p["by"] == "season"])
        return dict(text=title, report=r, missing=missing, extra=supplement(result, r))
    except Stop as exc:
        if str(exc) not in ("clarify", "question"):
            raise
        return dict(text=title, report=None, missing=missing or ["unbound"], extra=None)


def linked(report, brief):
    # Carry only the root index, never a growing chain of user-controlled contexts.
    return dict(report, context=dict(report["context"], brief=brief))


def bundle(result, sections, nodes=None, focus=None):
    contexts = [s["report"]["context"] if s["report"] else None for s in sections]
    check(any(contexts) or any(s.get("ask") for s in sections), "clarify")
    panels = [
        p for s in sections for report in (s["report"], (s["extra"] or {}).get("report"))
        if report for p in report["panels"]
    ]
    check(len(panels) <= 256 and sum(len(p["rows"]) for p in panels) <= 16000, "quota")
    context = dict(sections=contexts, questions=[objective(s["text"]) for s in sections])
    if nodes:
        context["nodes"] = nodes
    if focus is not None:
        context["focus_index"] = focus
    return dict(topic="brief", sections=sections, context=context, rows=result["rows"])


def investigate_brief(result, question, previous=None, *, prior_report=None):
    check(0 < len(question) <= MAX_TEXT, "question")
    text = question.strip()
    parent = previous if isinstance(previous, dict) else {}
    brief = parent.get("brief") or (parent if "sections" in parent else None)
    if brief:
        reference = REFERENCE.fullmatch(text)
        check(len(text) <= 240, "clarify")
        if brief.get("nodes") and "brief" not in parent and prior_report:
            check(prior_report.get("context") == parent, "clarify")
            old = prior_report["sections"]
            if any(s.get("ask") for s in old):
                if reference:
                    n = int(next(x for x in reference.groups()[:3] if x))
                    check(1 <= n <= len(old), "clarify")
                    if old[n-1].get("ask"):
                        _, choice = paragraph.response([old[n-1]], reference[4])
                        return bundle(result, paragraph.execute(
                            result, brief["nodes"], section, old, n-1, choice), brief["nodes"], n-1)
                else:
                    target, choice = paragraph.response(old, text)
                    return bundle(result, paragraph.execute(
                        result, brief["nodes"], section, old, target, choice), brief["nodes"], target)
        if not reference:
            if "brief" not in parent and "focus_index" in brief:
                focused = brief["sections"][brief["focus_index"]]
                check(focused, "clarify")
                return linked(answer(result, text, focused), brief)
            check("brief" in parent, "clarify")
            prior = {k: v for k, v in parent.items() if k != "brief"}
            return linked(answer(result, text, prior), brief)
        n = int(next(x for x in reference.groups()[:3] if x))
        parents = brief["sections"]
        check(1 <= n <= len(parents) and parents[n-1], "clarify")
        if re.fullmatch(r"more(?: details)?|展开|依据|明细", reference[4], re.I):
            if prior_report and prior_report.get("sections"):
                check(prior_report.get("context") == parent, "clarify")
                replay = prior_report["sections"][n-1]["report"]
            elif brief.get("operations"):
                replay = operations.topic(result, brief["questions"][n-1])["report"]
            elif brief.get("nodes") and parents[n-1].get("metric"):
                replay = investigate(result, parents[n-1])
            else:
                replay = section(result, brief["questions"][n-1])["report"]
            check(replay, "clarify")
            return linked(replay, brief)
        return linked(answer(result, reference[4], parents[n-1]), brief)
    body = HEADING.sub("", text, count=1) if not previous else text
    if not previous:
        body = re.sub(r"^(?:instructions?|objectives?|questions?|tasks?|goals?)\s*\n", "", body, count=1, flags=re.I)
        body = re.sub(r"\be\.g\.", "for example", body, flags=re.I)
        operations_plan = operations.document(result, body)
        if operations_plan:
            report = bundle(result, operations_plan)
            report["context"]["operations"] = True
            return report
    parts = [part.strip() for part in BREAK.split(body) if part.strip()]
    if parts and not previous and not any(NUMBER.match(part) for part in parts):
        clauses = paragraph.split(parts)
        if (len(clauses) > 1 or paragraph.month_only(text.rstrip(".?？。"))
                or any(rx.search(text) for rx in paragraph.SLOTS.values())):
            nodes = paragraph.plan(clauses)
            return bundle(result, paragraph.execute(result, nodes, section), nodes)
    if len(parts) <= 1:
        check(len(text) <= 240, "clarify")
        if previous or not parts or SHARED.search(text):
            return answer(result, body, previous)
        binding = compositional(result, objective(parts[0]))
        if not binding:
            return answer(result, body, previous)
        if not binding[1]:
            return binding[0]
        # A compound request can have both a diagnostic and a separate recommendation.
    check(len(parts) <= 12 and not previous, "clarify")
    numbered = bool(NUMBER.match(parts[0]))
    sections = []
    delivery = False
    for i, part in enumerate(parts, 1):
        mark = NUMBER.match(part)
        check(bool(mark) == numbered, "clarify")
        if mark:
            check(int(mark[1] or mark[2]) == i, "clarify")
            part = part[mark.end():].strip()
        check(0 < len(part) <= 240, "clarify")
        if SHARED.search(part) and not paragraph.needs_results(objective(part)):
            # A possessive within one explicit comparison can have a local antecedent.
            words = part.casefold()
            check(re.search(r"\btheir (?:drivers|factors)\b", words)
                  and not SHARED.search(re.sub(r"\btheir (?=drivers|factors)", "", words))
                  and {"profit", "sales", "drivers"} <= diagnostic(words), "clarify")
        if re.fullmatch(r"(?:(?:create|prepare|generate|a|the|in|present|slides?|deck|pptx?|powerpoint|"
                        r"presentation|to|your|results?|findings|report)\s*)+", part, re.I) and re.search(
                            r"ppt|powerpoint|slides?|deck|presentation", part, re.I):
            check(not delivery and i == len(parts), "clarify")
            delivery = True
            continue
        entry = section(result, part, sections)
        r = entry["report"]
        # Without explicit independent numbering, never let a filter leak or disappear.
        if not numbered:
            check(r and not r["context"].get("restricted"), "clarify")
        sections.append(entry)
    report = bundle(result, sections)
    if delivery:
        report["delivery"] = "presentation"
    return report
