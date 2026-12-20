"""Compile bounded requests into intersections of exact observations, never marginal guesses."""

import calendar
from decimal import Decimal as D
import re
import unicodedata

from .periods import compare, names
from .engine import display
from .reader import check

MONTHS = {
    n.casefold(): i
    for names in (calendar.month_abbr, calendar.month_name)
    for i, n in enumerate(names)
    if i
}
DATE = re.compile(
    r"(?<!\d)(?:(?P<year>\d{4})(?:[-/年](?P<month>\d{1,2})月?|年)?|(?P<cn>\d{1,2})月|(?P<en>\b(?:"
    + "|".join(MONTHS)
    + r")\b)(?:\s+(?P<y>\d{4}))?)(?!\d)"
)
AREA = r"\b(?:regions?|regional|areas?|states?|markets?|countr(?:ies|y))\b|地区|区域|各州|国家|市场|地域"
DOWN = r"\b(?:declines?|declined|drops?|dropped|fell|fall|decreases?|decreased|down|lost|loss|falling)\b|下滑|下降|跌幅|减少|下跌|降幅|拖累"
UP = r"\b(?:increased?|increases|grew|growth|gain|rose|rise)\b|增长|上升|增幅|上涨|增加"
RATE = r"百分比|(?<=下降)率|(?<=增长)率|%|\b(?:rate|percent|percentage)\b"
DELTA = r"\b(?:change|difference|delta|changed)\b|变化|变动|差额|环比"
METRICS = {
    "net": r"\bnet(?: revenue| sales)?\b|净收入|净额|净销售额",
    "gross": r"\bgross(?: sales| revenue)?\b|正向销售额?",
    "returns": r"\b(?:returns?|reversals?|refunds?)\b|退货额?|冲销额?",
    "profit": r"\bprofit\b|利润",
    "sales": r"\b(?:sales|revenue|gmv)\b|销售额?|营收|交易额|收入",
}
TREND = r"\b(?:trend|monthly|by month|over time|trends)\b|月度|每月|趋势|按月"
RESET = r"全期|全部时间|\ball time\b"
ALL = r"(?:所有|全部|各)(?:地区|区域|国家|市场)|\ball (?:regions|markets|countries)\b"
FILL = r"\b(?:over|what|was|were|is|are|it|its|had|has|how|much|did|show|give|me|with|that|please|which|about|and|the|for|of|in|during|from|to|between|by|vs|versus|compare|compared|only|instead|now|then|switch|at|a|an|amount|total)\b|请问|请|帮我|看一下|看看|多少|哪个|哪一|哪|金额|总额|合计|总计|上呢|改成|改为|换成|只看|仅看|对比|比较|如何|怎么样|情况|从|到|至|和|与|的|呢|那|再|看|按|是|在|了|吗|有|为"
RANK = r"\b(?:biggest|most|greatest|largest|steepest|worst|fastest)\b|最多|最大|最厉害|最严重"
DETAIL = r"(?:more(?: details?)?|details?|evidence|展开|继续|明细|依据)"
# A domain report can only be selected by known domain terms. Free modifiers must be bound.
DOMAIN = r"\b(?:forecasts?|predict|prediction|customers?|segments?|products?|sku|items?|rating|orders?|basket|warehouse|turnover|freight|transport|delivery|carrier|prices?|discounts?|volume|quantity|costs?|strategy|recommendations?|recommend|satisfaction|distribution|ranking|productivity|pricing|drivers?|countries|recommendation|customs|distance|cost|analysis)\b|预测|运输方式|运输|关税|运费|利润影响|仓储|季度|周转率?|配送|时效|承运商|满意度|距离|订单|每单|分布|新老|客户|用户|复购|客群|分群|商品|产品|品类|评分|排名|构成|折扣|单价|定价|成交|价格|销量|数量|件数|驱动|单位|成本|经营|建议|策略|各国|分析|各|影响|商"


def normalized(s):
    return unicodedata.normalize("NFKC", s).casefold().strip()


def take(pattern, text):
    left, n = re.subn(pattern, " ", text)
    return left, n


def empty(s):
    return not re.sub(r"[\s?？!,，。；、:：.]+", "", s)


def index(m):
    return int(m[:4]) * 12 + int(m[5:]) - 1


def periods(text, months, prior):
    requested = []
    text, last = take(r"\b(?:last|latest|most recent) month\b|最近一个月|最新月|最后一个月|末月", text)
    text, pair = take(r"\b(?:last|latest) (?:two|2) months\b|最近两个月|最后两个月|近两月", text)
    check(not (last and pair), "clarify")
    for match in DATE.finditer(text):
        y = match["year"] or match["y"]
        m = match["month"] or match["cn"] or MONTHS.get(match["en"])
        if not y:
            years = {x[:4] for x in prior or months}
            check(len(years) == 1, "clarify")
            y = years.pop()
        key = y if not m else f"{y}-{int(m):02d}"
        matches = [x for x in months if x.startswith(key)]
        check(matches, "clarify")
        requested.append(matches)
    text = DATE.sub(" ", text)
    text, reset = take(RESET, text)
    if last or pair:
        check(not requested and not reset and len(months) >= (2 if pair else 1), "clarify")
        return text, months[-2:] if pair else months[-1:], True
    check(len(requested) <= 2 and not (reset and requested), "clarify")
    if len(requested) == 2:
        check(requested[0][-1] < requested[1][0], "clarify")
    window = (
        [x for x in months if requested[0][0] <= x <= requested[-1][-1]]
        if requested
        else months if reset else prior or months
    )
    return text, window, bool(requested or reset)


def extract_group(text, groups):
    # Match whole Latin names. Ambiguous case folding cannot select a group.
    lookup = {}
    for group in groups:
        key = normalized(group)
        if key and key != "∅":
            for name in names(key):
                if name in text:
                    lookup.setdefault(name, []).append(group)
    selected = []
    for key in sorted(lookup, key=len, reverse=True):
        pat = (
            (r"(?<![a-z0-9_])" if key[0].isascii() else "")
            + re.escape(key)
            + (r"(?![a-z0-9_])" if key[-1].isascii() else "")
        )
        text, hits = take(pat, text)
        if hits:
            selected.extend(lookup[key])
    check(len(selected) <= 1, "clarify")
    return text, selected[0] if selected else None


def compile_scope(result, question, previous):
    text = normalized(question)
    prior = previous if isinstance(previous, dict) else {}
    if re.fullmatch(DETAIL + r"[?？]?", text):
        if previous in ("region", "sales") and result.get("cells"):
            return compile_scope(result, previous, None)
        return prior if prior.get("metric") else None
    matrix = result.get("cells", [])
    groups = {row[1] for row in matrix if row[1]}
    months = sorted({row[0] for row in matrix})
    text, group = extract_group(text, groups)
    text, reason = take(r"\b(?:why|drivers?|explain|contribution)\b|为什么|为何|原因|贡献|解释", text)
    if reason:
        check(groups and not group and not prior.get("group"), "clarify")
    comparison = compare(text, prior, months)
    before, target = [], []
    if comparison:
        text, before, target = comparison
        window, dated = before + target, True
    else:
        text, window, dated = periods(text, months, prior.get("target") or prior.get("months"))
    if group and not dated and prior.get("base"):
        before, target = prior["base"], prior["target"]
        window = before + target
    text, all_groups = take(ALL, text)
    text, region = take(AREA, text)
    if reason:
        region = 1
    text, rate = take(RATE, text)
    text, down = take(DOWN, text)
    text, up = take(UP, text)
    text, delta = take(DELTA, text)
    text, trend = take(TREND, text)
    text, rank = take(RANK, text)
    text, domain = take(DOMAIN, text)
    metrics = []
    for name, pattern in METRICS.items():
        text, n = take(pattern, text)
        if n:
            metrics.append(name)
    text, _ = take(FILL, text)
    check(empty(text) and not (down and up) and not (group and all_groups), "clarify")
    if reason and not (down or up):
        down = prior.get("change") == "down"
        up = prior.get("change") == "up"
    change = bool(
        before
        or reason
        or up
        or down
        or (delta and not (domain and re.search(r"价格|成本|单价|cost|price", question)))
    )
    check(not (domain and change), "clarify")
    check((not rate or change) and (not rank or up or down), "clarify")
    if (
        domain
        or len(metrics) > 1
        or not matrix
        or (
            region
            and not (
                metrics or trend or change or dated or group or all_groups or prior.get("restricted")
            )
            and matrix
            and "net" in matrix[0][2]
        )
    ):
        check(
            not (group or dated or all_groups or change or rank or rate or prior.get("restricted")),
            "clarify",
        )
        return None
    check(group or dated or all_groups or region or metrics or trend or change, "clarify")
    if (region or all_groups) and prior.get("group") and not all_groups and not group and not change:
        check(not metrics, "clarify")
    if not (group or region or all_groups):
        group = prior.get("group")
    grouped = bool(not group and (region or all_groups or prior.get("grouped")))
    check(not grouped or groups, "clarify")
    check(not (rank and not grouped), "clarify")
    metric = metrics[0] if metrics else prior.get("metric", "sales")
    available = matrix[0][2]
    if metric == "sales" and "sales" not in available:
        metric = "net"
    check(metric in available, "clarify")
    if change and not before:
        if len(window) == 1 and "环比" in question and months.index(window[0]) > 0:
            window = [months[months.index(window[0]) - 1], window[0]]
        check(len(window) >= 2 and index(window[-1]) - index(window[-2]) == 1, "clarify")
        # Never collapse an explicit long range into only the final pair.
        check(not dated or len(window) == 2, "clarify")
        window = window[-2:]
    check(not (trend and grouped and change), "clarify")
    return dict(
        group=group,
        grouped=grouped,
        **({"split": True} if grouped and trend else {}),
        base=before,
        target=target,
        metric=metric,
        months=window,
        restricted=bool(group or window != months),
        reason=bool(reason),
        rate=bool(rate),
        change=("down" if down else "up" if up else "delta") if change else None,
    )


def investigate(result, scope):
    months = scope["months"]
    metric = scope["metric"]
    group = scope["group"]
    grouped = scope["grouped"]
    change = scope["change"]
    cells = {}
    groups = set()
    for m, g, values, n in result["cells"]:
        if group and g != group:
            continue
        groups.add(g)
        if m not in months:
            continue
        key = (m, g if grouped else "")
        v, c = cells.get(key, (D(0), 0))
        cells[key] = (v + D(values[metric]), c + n)
    rows = []
    exact = {}
    leaders = []

    def get(m, g):
        check((m, g) in cells, "clarify")
        return cells[m, g]

    if grouped:
        check(len(groups) <= 200 and "∅" not in groups, "clarify")
    if change:
        check(
            grouped
            or not groups
            or all(
                {g for m, g, _, _ in result["cells"] if m == period and (not group or g == group)}
                == groups
                for period in months
            ),
            "clarify",
        )
        for g in sorted(groups) if grouped else [""]:

            def aggregate(period):
                points = [get(m, g) for m in period]
                return sum(v for v, n in points), sum(n for v, n in points)

            (before, n), (after, k) = aggregate(scope.get("base") or months[:1]), aggregate(
                scope.get("target") or months[1:]
            )
            diff = after - before
            if scope["rate"]:
                check(before > 0, "clarify")
                diff = diff * 100 / before
            exact[g or group or "Σ"] = diff
            rows.append([g or group or "Σ", display(diff), n + k, display(before), display(after)])
        rows.sort(key=lambda r: exact[r[0]] * (-1 if change == "up" else 1))
        if rows and (
            change == "down" and exact[rows[0][0]] < 0 or change == "up" and exact[rows[0][0]] > 0
        ):
            leaders = [r[0] for r in rows if exact[r[0]] == exact[rows[0][0]]]
    elif grouped:
        for g in sorted(groups):
            points = [cell for (m, key), cell in cells.items() if key == g]
            if points:
                total = display(sum(v for v, _ in points))
                rows.append([g, total, sum(n for _, n in points), total, None])
        rows.sort(key=lambda r: -D(r[1]))
    else:
        for m in months:
            if (m, "") not in cells:
                continue
            x, n = get(m, "")
            rows.append([m, display(x), n, display(x), None])
    check(rows, "clarify")
    panel = dict(
        metric=metric,
        by="group" if grouped else "comparison" if change else "month",
        rows=rows,
        groups=len(rows),
        value=None if change else display(sum(v for v, n in cells.values())),
        change=change,
        rate=scope["rate"],
    )
    panels = [panel]
    if scope.get("split"):
        check(len(rows) * len(months) <= 8000, "groups")
        for g, total, *_ in rows:
            series = []
            for m in months:
                x, n = cells.get((m, g), (None, 0))
                value = display(x) if n else None
                series.append([m, value, n, value, None])
            panels.append(
                dict(
                    metric=metric,
                    by="month",
                    series="group",
                    label=g,
                    shown=len(rows),
                    population=len(rows),
                    rows=series,
                    groups=len(months),
                    value=total,
                )
            )
    return dict(
        context=scope,
        topic="region" if grouped else "sales",
        leaders=leaders,
        netChange=display(sum(exact.values())) if change and not scope["rate"] else None,
        panels=panels,
        **{k: result[k] for k in ("currency", "sources", "rows", "links", "issues")},
    )
