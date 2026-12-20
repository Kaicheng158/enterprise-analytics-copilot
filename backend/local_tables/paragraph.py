"""A bounded, forward-only dependency graph for unnumbered business requests."""

from decimal import Decimal
import re

from .investigation import DATE, MONTHS, compile_scope, investigate, normalized
from .periods import names
from .reader import Stop, check

NEXT = re.compile(
    r"(?:[,，]\s*|\s+)(?:and\s+)?(?=(?:then|separately|also|next|finally)\b|再|然后|另外|同时|最后)"
    r"|[,，]\s*(?=(?:please\s+)?(?:show|compare|analyze|check|calculate|forecast|review)\b|请|分析|对比|查看)"
    r"|\s+and\s+(?=(?:show(?! counterexamples)|check|calculate|compare|analyze|review|give)\b)"
    r"|(?:然后|并且|同时)(?=查|看|按|分析|比较|计算)", re.I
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
    check(len(clauses) <= 12 and all(0 < len(c) <= 240 for c in clauses), "clarify")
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


def plan(clauses):
    nodes = []
    for i, title in enumerate(clauses):
        check(not UNSAFE.search(title) or needs_results(title), "clarify")
        reset = bool(INDEPENDENT.match(title))
        query = clean(INDEPENDENT.sub("", title))
        if reset:
            query = re.sub(r"^总体(?=销售|营收|收入)", "", query)
        check(query, "clarify")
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
        check(len(slots) <= 1, "clarify")
        slot = slots[0] if slots else ""
        month = month_only(query)
        if month and not slot and not link:
            slot, query = "month", month
        elif slot:
            query, count = SLOTS[slot].subn(" ", query)
            check(count == 1 and not link, "clarify")
        nodes.append(dict(title=title, query=query.strip(), slot=slot, link=link, reset=reset))
    return nodes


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


def resolve(result, node, last, value):
    link, slot = node["link"], node["slot"]
    if link:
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
    elif slot == "month":
        candidates = {}
        months = sorted({m for m, *_ in result.get("cells", [])})
        match = DATE.search(node["query"])
        number = int(match["cn"] or MONTHS.get(match["en"]))
        options = {m[:4] for m in months if int(m[5:]) == number}
        check(0 < len(options) <= 200, "clarify")
        for year in sorted(options):
            try:
                scope = compile_scope(result, node["query"], {"months": [f"{year}-{number:02d}"]})
                if scope and len(scope["months"]) == 1 and scope["months"][0].startswith(year):
                    candidates[year] = scope
            except Stop as exc:
                if str(exc) != "clarify":
                    raise
        selected = choose(node, "year", candidates, value)
        if isinstance(selected, dict):
            return selected
        scope = candidates[selected]
    else:
        scope = compile_scope(result, node["query"], None)
        check(scope and not scope["change"], "clarify")
        if slot == "region":
            check(not scope["group"] and not scope["grouped"], "clarify")
            options = [g for m, g, _, _ in result["cells"] if m in scope["months"] and g and g != "∅"]
        else:
            check(scope["months"] == sorted({m for m, *_ in result["cells"]}), "clarify")
            options = [m[:4] for m, g, _, _ in result["cells"] if not scope["group"] or g == scope["group"]]
        selected = choose(node, slot, options, value)
        if isinstance(selected, dict):
            return selected
        if slot == "region":
            scope.update(group=selected, restricted=True)
        else:
            scope.update(months=[m for m in scope["months"] if m[:4] == selected], restricted=True)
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


def execute(result, nodes, section, old=(), target=None, value=None):
    items = []
    active = set()
    for i, node in enumerate(nodes):
        last = items[-1] if i else None
        dependent = needs_results(node["query"])
        if old and i != target and not (node["link"] and i-1 in active) and not dependent:
            items.append(old[i])
            continue
        active.add(i)
        if node["link"] or node["slot"]:
            try:
                item = resolve(result, node, last, value if target == i else None)
            except Stop as error:
                if str(error) not in ("question", "clarify"):
                    raise
                item = wait(node, missing(node["query"]))
        else:
            # A bare second objective after an explicit filter has ambiguous scope.
            if last and not node["reset"] and last["report"]:
                check(not last["report"]["context"].get("restricted"), "clarify")
            if last and not node["reset"] and not last["report"]:
                # Unknown filters must not turn a repeated measure into an all-data answer.
                term = node["query"].casefold()
                check(not SIMPLE.fullmatch(term) or term not in nodes[i-1]["query"].casefold(), "clarify")
            item = section(result, node["query"], items)
            item["text"] = node["title"]
            if not item["report"] and not dependent:
                item = wait(node, missing(node["query"]))
        items.append(item)
    return items


def response(items, text):
    pending = [(i, s["ask"]) for i, s in enumerate(items) if "ask" in s]
    word = normalized(text)
    matches = [(i, choice) for i, ask in pending for choice in ask["choices"]
               if word in names(normalized(choice))]
    check(len(matches) == 1, "clarify")
    return matches[0]
