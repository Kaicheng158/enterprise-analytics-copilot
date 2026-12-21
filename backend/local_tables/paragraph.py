"""A bounded, forward-only dependency graph for multi-objective business requests."""

from decimal import Decimal
import re

from .investigation import DATE, METRICS, MONTHS, compile_scope, investigate, normalized
from .periods import PERIOD, VS, names
from .objectives import diagnostic
from . import requirements, region_scope
from .reader import Stop, check

NEXT = re.compile(
    r"(?:[,，]\s*|\s+)(?:and\s+)?(?=(?:then|separately|also|next|finally)\b|再|然后|另外|同时|最后)"
    r"|[,，]\s*(?=(?:please\s+)?(?:show|compare|analyze|check|calculate|forecast|review)\b|请|分析|对比|查看)"
    r"|\s+and\s+(?=(?:show(?! counterexamples)|check|calculate|compare|analyze|review|give)\b)"
    r"|(?<=[^,，\s])(?:(?:然后|并且|同时)(?=查|看|按|分析|比较|计算)|并(?=计算))", re.I
)
JOIN = re.compile(r"\s+and\s+|和|以及|及", re.I)
SIMPLE = re.compile(
    r"(?:(?:monthly|total)\s+)?(?:revenue|sales|profit|warehouse costs?|delivery costs?|"
    r"transport costs?|returns|order frequency|average order value|distance)"
    r"|(?:月度|总体)?(?:销售额|收入|营收|利润|仓储成本|配送成本|运输成本|距离|里程|客单价|退货额)", re.I
)
INTRO = re.compile(
    r"^(?:(?:first|please|next|then|also|finally|show(?: me)?|check|give me|look at|the)\b[\s,:]*"
    r"|请问|请|先|帮我|分析|再|看看|看一下|查看|看|查|接着|然后|同时|最后)+", re.I
)
INDEPENDENT = re.compile(r"^(?:separately\b|independently\b|另外|另行|单独)[,\s，]*", re.I)
UNSAFE = re.compile(
    r"\b(?:exclude\w*|except|unless|without|only|ignore|don't|not|if|excluding|these|those|above|all questions)\b"
    r"|不要|不含|排除|忽略|只看|仅限|只限|仅看|除外|如果|所有问题|以下|上述|其中|[：:]", re.I
)
SLOTS = {
    "region": re.compile(r"\b(?:a |one |the )?(?:specific|given|selected|particular) (?:region|market)\b|(?:某一?个?|指定|特定)(?:地区|区域|市场)", re.I),
    "year": re.compile(r"\b(?:a |one |the )?(?:specific|given|selected|particular) year\b|(?:某一?个?|指定|特定)年(?:份)?", re.I),
}
GROUP = re.compile(r"(?:break (?:it|that|this) down |split (?:it|this) |(?:it )?)by (?:region|market)s?|按(?:地区|区域|市场)(?:拆分|细分|展开|分组|分解)?", re.I)
TREND = re.compile(r"(?:(?:its|their|that region's|the same region's|that market's) |(?:该地区|该区域|它)的?)?(?:(?:monthly|sales|revenue) )*trend|(?:该地区|该区域|它)的?(?:月度|销售额|每月)*趋势", re.I)
LEADER = re.compile(r"(?:its |the )?(?:leader|top (?:region|market)|leading region|highest ranked region)(?:'s|’s)? (?:monthly |sales |revenue )*trend|(?:第一名|排名第一的地区|最高的地区|领先地区)的?(?:月度|销售额|每月)*趋势", re.I)
SAME = re.compile(r"^(?:for the same (?:period|year)|in the same (?:period|year)|同期|同一时期|同年)[,，\s]*", re.I)
DETAIL = re.compile(r"(?:more(?: details)?|evidence|展开|依据|明细)", re.I)


ACTION = re.compile(
    r"(?:(?:give|make|generate|provide|offer|suggest|a|some|comprehensive|management|business|"
    r"recommendations?|recommend|actions?|strategies)\s+)+"
    r"based on (?:(?:these|those|our|the|your|previous|above)\s+)*(?:results?|analysis|findings|evidence|insights?)"
    r"|(?:根据|基于)(?:以上|上述|这些|前述)?(?:发现|结果|分析|证据)(?:给出|提出)?(?:行动|经营)?建议", re.I
)


def needs_results(text):
    return bool(ACTION.fullmatch(text) and re.search("recommend|actions?|strategies|建议", text, re.I))


def clean(text):
    return INTRO.sub("", text.strip()).strip(" ,，")


def split(parts):
    clauses = []
    for part in parts:
        head = INDEPENDENT.match(part)
        chunks = NEXT.split(part[head.end():] if head else part)
        if head:
            chunks[0] = head[0] + chunks[0]
        for title in chunks:
            check(title.strip(), "clarify")
            # A coordinated entity or a shared modifier must remain intact.
            pieces = JOIN.split(title)
            if len(pieces) > 1 and all(SIMPLE.fullmatch(clean(p)) for p in pieces):
                clauses.extend(pieces)
            else:
                clauses.append(title)
    check(len(clauses) <= 12, "clarify")
    check(all(0 < len(c) <= 240 for c in clauses), "clarify")
    return clauses


def month_only(query):
    """A month without a year can be bound only inside a verified calendar."""
    def replace(match):
        return str("一 二 三 四 五 六 七 八 九 十 十一 十二".split().index(match[0]) + 1)

    text = re.sub(r"(?<![一二三四五六七八九十])(?:十[一二]?|[一二三四五六七八九])(?=月)", replace, normalized(query))
    matches = list(DATE.finditer(text))
    if len(matches) == 1 and not (matches[0]["year"] or matches[0]["y"]):
        return text
    return ""


def plan(clauses, specs=None):
    nodes = []
    for i, title in enumerate(clauses):
        spec = (specs or {}).get(i)
        if spec:
            node = forecast_node(spec)
            nodes.append(node)
            continue
        reset = bool(INDEPENDENT.match(title))
        query = clean(INDEPENDENT.sub("", title))
        if reset:
            query = re.sub(r"^总体(?=销售|营收|收入)", "", query)
        check(query, "clarify")
        if not needs_results(query):
            scope_text = query
            if {"profit", "sales", "drivers"} <= diagnostic(query.casefold()):
                # The possessive belongs to an explicit pair in this clause.
                scope_text = re.sub(r"\btheir (?=drivers|factors)", "", query, flags=re.I)
            ambiguous = re.search(r"\b(?:their|same|throughout)\b|同一", SAME.sub("", scope_text), re.I)
            check(not UNSAFE.search(scope_text) and (not ambiguous or TREND.fullmatch(query)), "clarify")
        link = ""
        if LEADER.fullmatch(query):
            link = "leader"
        elif GROUP.fullmatch(query):
            link = "group"
        elif TREND.fullmatch(query) and i:
            link = "trend"
        elif SAME.match(query):
            link = "period"
            query = SAME.sub("", query)
        check(not link or (i and not reset), "clarify")
        slots = [key for key, rx in SLOTS.items() if rx.search(query)]
        for slot in slots:
            query, count = SLOTS[slot].subn(" ", query)
            check(count == 1 and not link, "clarify")
        month = month_only(query)
        if month and not link:
            query = month
            slots = ["month"] + [s for s in slots if s != "year"]
        if slots and not reset and i:
            # The nearest usable scope can precede an intervening evidence gap.
            start = next((j for j in reversed(range(i)) if nodes[j]["reset"]), 0)
            parents = list(range(start, i))
        elif needs_results(query):
            parents = list(range(i))
        elif link:
            parents = [i-1]
        else:
            parents = []
        nodes.append(dict(title=title, query=query.strip(), slot=slots[0] if slots else "",
                          slots=slots, link=link, reset=reset, parents=parents))
    return nodes


def forecast_node(spec):
    title, request, gap = requirements.compile_goal(spec)
    query = clean(INDEPENDENT.sub("", request or spec["base"]))
    if UNSAFE.search(query) and not gap:
        if not requirements.METHOD.search(query):
            raise Stop("clarify")
        gap = "method"
    return dict(title=title, query=query, forecast_spec=spec, blocked=gap,
                reset=bool(INDEPENDENT.match(spec["base"])), parents=[], link="", slot="")


def wait(node, reason, **metadata):
    return dict(text=node["title"], missing=[reason], report=None, extra=None, **metadata)


def choose(node, slot, values, value):
    choices = sorted(set(values))
    check(choices and len(choices) <= 200, "clarify")
    if value is not None:
        check(value in choices, "clarify")
        return value
    if len(choices) == 1:
        return choices[0]
    return wait(node, "selection", ask=dict(slot=slot, choices=choices))


def bind_slots(result, node, last, value, bound):
    """Select a time before offering regions. Choices come only from that intersection."""
    prior = (last.get("report") or {}).get("context", {}) if last and not node["reset"] else {}
    if last and not node["reset"] and (last.get("ask") or "dependency" in last["missing"]):
        return wait(node, "dependency")
    slots = node.get("slots", [node["slot"]])
    query = node["query"]
    cells = result.get("cells", [])
    months = sorted({m for m, *_ in cells})
    inherited = {}
    if prior.get("metric"):
        check(not prior.get("change"), "clarify")
        inherited["metric"] = prior["metric"]
        if "region" not in slots:
            inherited["group"] = prior.get("group")
        if "year" not in slots:
            inherited["months"] = prior["months"]
    selected = dict(bound)
    pending = value

    def pick(field, options):
        nonlocal pending
        supplied = selected.get(field)
        if supplied is None:
            supplied, pending = pending, None
        chosen = choose(node, field, options, supplied)
        if isinstance(chosen, dict):
            return dict(chosen, bound=selected)
        selected[field] = chosen
        return chosen

    if "month" in slots:
        match = DATE.search(query)
        number = int(match["cn"] or MONTHS.get(match["en"]))
        years = {m[:4] for m in inherited.get("months", months)}
        candidates = {}
        for m in months:
            if m[:4] not in years or int(m[5:]) != number:
                continue
            try:
                scope = compile_scope(result, query, dict(inherited, months=[m]))
                if (scope and scope["months"] == [m] and not scope["change"] and
                        any(t == m and (not scope["group"] or g == scope["group"]) for t,g,*_ in cells)):
                    candidates[m[:4]] = scope
            except Stop as error:
                if str(error) != "clarify":
                    raise
        year = pick("year", candidates)
        if isinstance(year, dict):
            return year
        scope = candidates[year]
    else:
        scope = compile_scope(result, query, inherited)
        check(scope and not scope["change"], "clarify")
        if "year" in slots:
            check(scope["months"] == months, "clarify")
            year = pick("year", {m[:4] for m,g,*_ in cells if not scope["group"] or g == scope["group"]})
            if isinstance(year, dict):
                return year
            scope.update(months=[m for m in months if m.startswith(year)], restricted=True)
    if "region" in slots:
        check(not scope["group"] and not scope["grouped"], "clarify")
        window = set(scope["months"])
        region = pick("region", {g for m,g,*_ in cells if m in window and g and g != "∅"})
        if isinstance(region, dict):
            return region
        scope.update(group=region, restricted=True)
    check(pending is None, "clarify")
    return dict(text=node["title"], report=investigate(result, scope), extra=None, missing=[])


def resolve(result, node, last, value, bound):
    if not node["link"]:
        return bind_slots(result, node, last, value, bound)
    link = node["link"]
    if not last["report"]:
        return wait(node, "dependency")
    prior = last["report"]["context"]
    check(prior.get("metric") and not prior.get("change"), "clarify")
    scope = dict(prior)
    scope.pop("split", None)
    if link == "group":
        check(not prior["group"], "clarify")
        scope.update(grouped=True)
    elif link == "leader":
        check(prior["grouped"], "clarify")
        if re.search("sales|revenue|销售额", node["query"], re.I):
            check(prior["metric"] in ("sales", "net"), "clarify")
        totals = {}
        for m, g, amounts, _ in result["cells"]:
            if m in prior["months"]:
                totals[g] = totals.get(g, Decimal(0)) + Decimal(amounts[prior["metric"]])
        check(totals and "∅" not in totals, "clarify")
        top = max(totals.values())
        selected = choose(node, "region", [g for g in totals if totals[g] == top], value)
        if isinstance(selected, dict):
            return selected
        scope.update(group=selected, grouped=False, restricted=True)
    elif link == "period":
        scope = compile_scope(result, node["query"], prior)
        check(scope and scope["months"] == prior["months"], "clarify")
    else:
        check(not prior["grouped"], "clarify")
        if re.search("地区|区域|region|market", node["query"], re.I):
            check(prior["group"], "clarify")
        if re.search("sales|revenue|销售额", node["query"], re.I):
            check(prior["metric"] in ("sales", "net"), "clarify")
    return dict(text=node["title"], report=investigate(result, scope), extra=None, missing=[])


def missing(query):
    for code, pattern in (
        ("distance", "距离|里程|distance|mileage"),
        ("realized_profit", "利润|profit"),
        ("storage", "仓储|warehouse|storage"),
        ("customer", "客户|customer"),
        ("period", r"\d{4}|月|year|quarter"),
    ):
        if re.search(pattern, query, re.I):
            return code
    return "unbound"


def independent(prior, current, query):
    """Do not infer a reset from a line break, punctuation or an item number."""
    if not current:
        return False
    # Both clauses name their own filters. A missing filter could still be inherited.
    if current.get("metric"):
        if prior.get("group") and not current.get("group"):
            return bool(current.get("split") and re.search(r"monthly|月度|每月", query, re.I))
        if DATE.search(query):
            return True
        return bool(current.get("group") and prior.get("group")
                    and current["months"] == prior["months"])
    return False


def closed_comparison(text):
    """A complete comparison has two local operands and no free filter."""
    periods = list(PERIOD.finditer(text))
    if len(periods) != 2 or not re.fullmatch(
        rf"\s*(?:{VS})\s*", text[periods[0].end():periods[1].start()]
    ):
        return False
    remaining = (text[:periods[0].start()] + text[periods[1].end():]).strip()
    return any(re.fullmatch(metric, remaining) for metric in METRICS.values())


def protect_scope(items, nodes, current, query):
    # A gap is not an instruction to reset a filter. Look back through gaps to
    # the last usable scope, or stop at an explicit change of scope.
    if not current:
        return
    for i in reversed(range(len(items))):
        step, node = items[i], nodes[i]
        if step["report"]:
            prior = step["report"]["context"]
            if prior.get("restricted"):
                check(independent(prior, current["context"], query), "clarify")
            break
        if current["context"].get("metric"):
            previous = node["query"].casefold()
            bare = SIMPLE.fullmatch(query)
            if bare and not closed_comparison(previous):
                check(not step.get("ask") and not any(
                    re.search(pattern, previous) and re.search(pattern, query.casefold())
                    for pattern in METRICS.values()), "clarify")
            if step.get("ask") or "dependency" in step["missing"]:
                check(current["context"].get("restricted"), "clarify")
        if node["reset"]:
            break


def execute(result, nodes, section, old=(), target=None, value=None):
    items = []
    active = set()
    views = {}
    for i, node in enumerate(nodes):
        last = items[-1] if i else None
        dependent = needs_results(node["query"])
        parents = node.get("parents")
        if parents is None:  # Pre-C3 signed plans have only implicit edges.
            parents = range(i) if dependent else [i-1] if node["link"] else []
        changed = i in target if isinstance(target, set) else i == target
        if old and not changed and not active.intersection(parents):
            items.append(old[i])
            continue
        active.add(i)
        if node.get("blocked"):
            item = wait(node, node["blocked"])
        elif (node.get("region_scope") or {}).get("pending"):
            ask = region_scope.pending_choices(result, node["region_scope"])
            item = wait(node, "scope", ask=ask)
        elif node.get("region_scope"):
            rule = node["region_scope"]
            try:
                key = rule["op"], rule["group"]
                if key not in views:
                    views[key] = region_scope.project(result, rule)
                scoped = views[key]
                check(not (node["link"] or node["slot"] or dependent), "clarify")
                item = section(scoped,node["query"])
                check(item["report"] and not item["extra"],"clarify")
                item["text"] = node["title"]
                item["report"] = region_scope.evidence(item["report"],rule,scoped)
            except Stop as exc:
                if str(exc) not in ("question","clarify"):
                    raise
                item = wait(node,"scope")
        elif node["link"] or node["slot"]:
            try:
                bound = old[i].get("bound", {}) if old and target == i else {}
                context = last
                if node["slot"] and not node["reset"]:
                    for pos in reversed(range(i)):
                        context = items[pos]
                        if (context["report"] or context.get("ask") or "dependency" in context["missing"]
                                or nodes[pos]["reset"]):
                            break
                item = resolve(result, node, context, value if target == i else None, bound)
            except Stop as error:
                if str(error) not in ("question", "clarify"):
                    raise
                item = wait(node, missing(node["query"]))
        else:
            item = section(result, node["query"], items)
            item["text"] = node["title"]
            if last and not node["reset"] and not dependent:
                protect_scope(items, nodes, item["report"], node["query"])
        items.append(item)
    return items


def response(items, text):
    pending = [(i, s["ask"]) for i, s in enumerate(items) if "ask" in s]
    word = normalized(text)
    # Exact values take priority over a small, fully consumed reply envelope.
    if not any(word in names(normalized(v)) for _, ask in pending for v in ask["choices"]):
        word = re.sub(r"^(?:i meant |please use |use |choose |选择|就选|改为|请用|选)\s*", "", word)
        word = re.sub(r"(?:,? please|年|吧|。|[.!])$", "", word).strip()
    matches = [(i, choice) for i, ask in pending for choice in ask["choices"]
               if word in names(normalized(choice))]
    check(len(matches) == 1, "clarify")
    return matches[0]
