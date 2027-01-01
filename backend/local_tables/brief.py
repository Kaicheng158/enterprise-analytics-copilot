"""Bounded investigation of independent objectives on one authorized revision."""

import re

from backend.planning.span_plan import MOCK
from . import operations, paragraph, requirements, region_scope, scope_validation
from .facets import parse_request
from .investigation import AREA, DOMAIN, compile_scope, investigate
from .objectives import compositional, separate_task
from .outlook import FOLLOWUP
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
            # A recommendation that relies on several findings needs evidence
            # from each supported perspective, including regional comparisons.
            used = {p["by"] for p in related}
            for step in previous:
                for panel in step["report"]["panels"]:
                    if (panel["by"] not in used and panel["by"] == "group"
                            and panel["metric"] in ("sales", "net", "profit")):
                        related.append(panel)
                        used.add(panel["by"])
            if not related:
                return dict(text=title, report=None, missing=["dependency"], extra=None)
            action["report"]["panels"] = related
            action["report"]["context"]["depends_on"] = list(range(1, len(previous)+1))
        return dict(action, text=title)
    missing = []
    # Explicitly separate questions with a known missing measure from related evidence.
    if re.search(r"距离|里程|\b(?:distance|mileage)\b", query, re.I):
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


def linked(report, brief, index=None):
    # Carry only the root index, never a growing chain of user-controlled contexts.
    context = dict(report["context"], brief=brief)
    if report["topic"] == "outlook" or report.get("scope"):
        context["detail_index"] = index
    return dict(report, context=context)


def bundle(result, sections, nodes=None, focus=None, delivery=False, revised=None):
    contexts = [s["report"]["context"] if s["report"] else None for s in sections]
    check(any(contexts) or any(s.get("ask") for s in sections) or revised is not None, "clarify")
    panels = [
        p for s in sections for report in (s["report"], (s["extra"] or {}).get("report"))
        if report for p in report["panels"]
    ]
    check(len(panels) <= 256 and sum(len(p["rows"]) for p in panels) <= 16000, "quota")
    context = dict(sections=contexts, questions=[objective(s["text"]) for s in sections])
    if nodes:
        context["nodes"] = nodes
        if any(n.get("forecast_spec") for n in nodes):
            context["forecast_policy"] = requirements.FORECAST_POLICY
            context["scope_policy"] = region_scope.POLICY
    if focus is not None:
        context["focus_index"] = focus
    report = dict(topic="brief", sections=sections, context=context, rows=result["rows"])
    scoped = next((s["report"]["scope"] for s in sections if (s["report"] or {}).get("scope")), None)
    if scoped and nodes and all(n.get("region_scope") == nodes[0].get("region_scope") for n in nodes):
        report.update(rows=scoped["rows"], source_rows=result["rows"])
    if revised is not None:
        report["changed_forecasts"] = [revised]
    if delivery:
        report["delivery"] = "presentation"
        context["delivery"] = True
    return report


def resume(result, brief, old, target, choice):
    nodes = brief["nodes"]
    items = paragraph.execute(result, nodes, section, old, target, choice)
    return bundle(result, items, nodes, target, brief.get("delivery"))


def independent_clause(result, text):
    """Recognize a closed business request without running a forecast."""
    query = objective(paragraph.clean(paragraph.INDEPENDENT.sub("", text)))
    if requirements.FORECAST.search(query):
        return False
    if (separate_task(query) or paragraph.SIMPLE.fullmatch(query)
            or paragraph.needs_results(query) or paragraph.DETAIL.fullmatch(query)):
        return True
    try:
        # This grammar consumes every filter and checks it against the source.
        if parse_request(query.casefold(), None):
            return True
        scope = compile_scope(result, query, None)
        # None means a fully consumed domain request with no scalar scope.
        return bool(scope or re.search(DOMAIN+"|"+AREA, query, re.I))
    except Stop as exc:
        if str(exc) not in ("clarify","question"):
            raise
        return False


def constraint_reply(result, text):
    if FOLLOWUP.fullmatch(text) or paragraph.DETAIL.fullmatch(text):
        return False
    if requirements.requirement(text):
        return True
    return not independent_clause(result, text)


def revise_forecast(result, brief, root, text, reference):
    nodes = list(brief.get("nodes", []))
    goals = [i for i,n in enumerate(nodes) if n.get("forecast_spec")]
    constraint = reference[4] if reference else text
    if not goals or not constraint_reply(result, constraint):
        return None
    if reference:
        index = int(next(x for x in reference.groups()[:3] if x))-1
        if index not in goals:
            return None
        check(not requirements.TARGET.search(constraint), "clarify")
    else:
        targets = requirements.references(text, goals)
        check(len(targets)==1, "clarify")
        index = targets[0]
    check(root and root["context"] == brief, "clarify")
    if not reference and not requirements.REFERENCE.search(constraint):
        region_scope.check_subjects(result, [constraint])
    spec = requirements.revise(nodes[index]["forecast_spec"], constraint, result)
    nodes[index] = dict(paragraph.forecast_node(spec), region_scope=nodes[index].get("region_scope"))
    items = paragraph.execute(result, nodes, section, root["sections"], index)
    return bundle(result, items, nodes, index, brief.get("delivery"), revised=index)


def investigate_brief(result, question, previous=None, *, prior_report=None, root_report=None,
                      planner=MOCK, revision="0"*64, recheck=None, rescope=None):
    check(0 < len(question) <= MAX_TEXT, "question")
    text = question.strip()
    from .forecast_guidance import is_guidance
    # Advice needs no planner. A specialist handoff has already gone through
    # the live preflight, so never attach its receipt to a local advisory.
    if (rescope is not None or planner is not None) and (previous is None or is_guidance(prior_report)
            or (prior_report or {}).get("focus", {}).get("local") is True):
        from .advisory import method_advice
        advice = method_advice(result, text, prior_report, rescope)
        if advice is not None:
            return advice
        if is_guidance(prior_report):
            from .decision import local_report
            # No fallback to a global specialist when a scope is inherited.
            return local_report(result, text, prior_report, rescope)
    # A provider's specialist handoff (no planner or rescope) cannot
    # manufacture a local decision or inherit a different branch.
    if (rescope is not None or planner is not None) and (
            previous is None or (prior_report or {}).get("focus", {}).get("local") is True):
        from .decision import local_report
        local = local_report(result, text, prior_report, rescope)
        if local is not None:
            return local
    parent = previous if isinstance(previous, dict) else {}
    brief = parent.get("brief") or (parent if "sections" in parent else None)
    if brief:
        reference = REFERENCE.fullmatch(text)
        check(len(text) <= 240, "clarify")
        root = root_report if "brief" in parent else prior_report
        if root is not None:
            check(root.get("context") == brief, "clarify")
        nodes = brief.get("nodes", ())
        if any(n.get("forecast_spec") for n in nodes):
            changed = proof = None
            if not reference and planner is not None and scope_validation.candidate(text,planner):
                changed,proof = scope_validation.verify(result,nodes,[text],planner,revision,recheck,follow=True)
            if reference:
                i = int(next(x for x in reference.groups()[:3] if x))-1
                check(0 <= i < len(nodes), "clarify")
                rule = nodes[i].get("region_scope") or {}
                if rule.get("pending"):
                    check(root and root["sections"][i].get("ask"), "clarify")
                    _, group = paragraph.response([root["sections"][i]], reference[4])
                    changed = list(nodes)
                    selected = dict(target=rule["target"], op="include", group=group)
                    changed[i] = dict(nodes[i], region_scope=selected)
            if not changed:
                changed = region_scope.revise(result,nodes,text)
            if changed:
                check(root and root["context"] == brief, "clarify")
                updates = {i for i,n in enumerate(changed)
                           if n.get("region_scope") != nodes[i].get("region_scope")}
                items = paragraph.execute(result,changed,section,root["sections"],updates)
                report = bundle(result,items,changed,delivery=brief.get("delivery"))
                report["changed_scope"] = sorted(updates)
                if proof:
                    report["planning"] = proof
                return report
        amended = revise_forecast(result, brief, root, text, reference)
        if amended is not None:
            return amended
        if any(n.get("region_scope") for n in nodes):
            index = (int(next(x for x in reference.groups()[:3] if x))-1
                     if reference else parent.get("detail_index",brief.get("focus_index",-1)))
            check(root and 0 <= index < len(nodes), "clarify")
            item = root["sections"][index]["report"]
            check(item,"clarify")
            query = reference[4] if reference else text
            if paragraph.DETAIL.fullmatch(query):
                return linked(item, brief, index)
            check(FOLLOWUP.fullmatch(query) and item["topic"]=="outlook", "clarify")
            rule = nodes[index].get("region_scope")
            view = region_scope.project(result,rule) if rule else result
            detail = answer(view,query,item["context"])
            return linked(region_scope.evidence(detail,rule,view),brief,index)
        if root and brief.get("nodes"):
            old = root["sections"]
            # After a drill-down, a bare place may be a new filter on that drill.
            # Only a targeted answer can resume a different pending objective.
            if any(s.get("ask") for s in old) and (reference or "brief" not in parent):
                if reference:
                    n = int(next(x for x in reference.groups()[:3] if x))
                    check(1 <= n <= len(old), "clarify")
                    if old[n-1].get("ask"):
                        _, choice = paragraph.response([old[n-1]], reference[4])
                        return resume(result, brief, old, n-1, choice)
                else:
                    target, choice = paragraph.response(old, text)
                    return resume(result, brief, old, target, choice)
        if not reference:
            if "brief" not in parent and "focus_index" in brief:
                focused = brief["sections"][brief["focus_index"]]
                check(focused, "clarify")
                return linked(answer(result, text, focused), brief, brief["focus_index"])
            check("brief" in parent, "clarify")
            prior = {k: v for k, v in parent.items() if k not in ("brief","detail_index")}
            return linked(answer(result, text, prior), brief, parent.get("detail_index"))
        n = int(next(x for x in reference.groups()[:3] if x))
        parents = brief["sections"]
        check(1 <= n <= len(parents) and parents[n-1], "clarify")
        if re.fullmatch(r"more(?: details)?|展开|依据|明细", reference[4], re.I):
            if root:
                replay = root["sections"][n-1]["report"]
            elif brief.get("operations"):
                replay = operations.topic(result, brief["questions"][n-1])["report"]
            elif brief.get("nodes") and parents[n-1].get("metric"):
                replay = investigate(result, parents[n-1])
            else:
                replay = section(result, brief["questions"][n-1])["report"]
            check(replay, "clarify")
            return linked(replay, brief, n-1)
        return linked(answer(result, reference[4], parents[n-1]), brief, n-1)
    if previous:
        if parent.get("forecast_spec") and constraint_reply(result, text):
            check(prior_report and prior_report["context"] == parent and len(text) <= 240, "clarify")
            node = paragraph.forecast_node(parent["forecast_spec"])
            source = bundle(result, [dict(text=node["title"],report=prior_report,missing=[],extra=None)], [node])
            return revise_forecast(result, source["context"], source, text, None)
        report = answer(result, text, previous)
        if parent.get("forecast_spec") and report["topic"] == "outlook":
            report["context"]["forecast_spec"] = parent["forecast_spec"]
        return report
    body = HEADING.sub("", text, count=1)
    body = re.sub(r"^(?:instructions?|objectives?|questions?|tasks?|goals?)\s*\n", "", body, count=1, flags=re.I)
    body = re.sub(r"\be\.g\.", "for example", body, flags=re.I)
    main, *diagram = operations.SCHEMA.split(body)
    parts = [part.strip() for part in BREAK.split(main) if part.strip()]
    check(parts, "clarify")
    numbered = bool(NUMBER.match(parts[0]))
    titles = []
    for i, part in enumerate(parts, 1):
        mark = NUMBER.match(part)
        check(bool(mark) == numbered, "clarify")
        if mark:
            check(int(mark[1] or mark[2]) == i, "clarify")
            part = part[mark.end():].strip()
        else:
            part = re.sub(r"^[-•*]\s+", "", part)
        check(part, "clarify")
        titles.append(part)

    # A schema diagram has its own strict grammar. Its lines are never tasks.
    if diagram:
        check(len(diagram) == 1, "clarify")
        operations.diagram(diagram[0])
    check(len(titles) <= 12 and all(len(t) <= 240 for t in titles), "clarify")
    rule = None
    candidates = []
    if any(requirements.FORECAST.search(t) for t in titles):
        parts = paragraph.split(titles)
        if planner is not None:
            candidates = [t for t in parts if scope_validation.candidate(t,planner)]
            parts = [t for t in parts if t not in candidates]
        titles, rule = region_scope.split(result,parts)
    plan = None if rule or candidates else operations.document(result, "\n".join(titles))
    check(not diagram or plan, "clarify")
    if plan:
        return operations_bundle(result, plan)

    # Numbering checks sequence integrity. It supplies no scope or permissions.
    delivery = is_delivery(titles[-1])
    if delivery:
        titles.pop()
    check(titles and not any(map(is_delivery, titles)), "clarify")
    clauses, specs = requirements.bind(paragraph.split(titles), lambda c: independent_clause(result, c))
    region_scope.check_subjects(result, [
        c for spec in specs.values() for c in spec["constraints"]
        if not requirements.REFERENCE.search(c)
    ])
    if rule or candidates:
        nodes = region_scope.bind(paragraph.plan(clauses,specs),rule)
        if candidates:
            nodes,proof = scope_validation.verify(result,nodes,candidates,planner,revision,recheck)
        report = bundle(result,paragraph.execute(result,nodes,section),nodes,delivery=delivery)
        if candidates:
            report["planning"] = proof
        return report
    if len(clauses)==1 and specs and not numbered and not delivery:
        node = paragraph.forecast_node(specs[0])
        check(not node["blocked"], "clarify")
        report = answer(result, objective(node["query"]))
        report["context"]["forecast_spec"] = specs[0]
        return report
    if (len(clauses) == 1 and not numbered and not delivery and not paragraph.month_only(clauses[0])
            and not any(rx.search(clauses[0]) for rx in paragraph.SLOTS.values())):
        query = clauses[0]
        if SHARED.search(query):
            return answer(result, query)
        binding = compositional(result, objective(query))
        if not binding:
            return answer(result, query)
        if not binding[1]:
            return binding[0]
    nodes = paragraph.plan(clauses, specs)
    return bundle(result, paragraph.execute(result, nodes, section), nodes, delivery=delivery)


def operations_bundle(result, plan):
    report = bundle(result, plan)
    report["context"]["operations"] = True
    report["context"]["questions"] = [s["text"] for s in plan]
    return report


def is_delivery(text):
    return bool(re.fullmatch(
        r"(?:(?:create|prepare|generate|a|the|in|present|slides?|deck|pptx?|powerpoint|"
        r"presentation|to|your|results?|findings|report)\s*)+", text, re.I)
        and re.search(r"ppt|powerpoint|slides?|deck|presentation", text, re.I))
