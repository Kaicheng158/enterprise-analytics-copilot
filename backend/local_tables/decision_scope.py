"""Local-only scope binding for signed Studio comparisons. No provider-supplied filters."""
import re
import unicodedata

from . import product_inquiry
from .live_evidence import check_scope, ordered, winners
from .ranking import candidate_panels, oversized_items
from .reader import Stop, check

PERIOD = re.compile(
    r"(?<!\d)((?:19|20)\d\d)(?:年)?(?:"
    r"(?:[-/]|(?<=年))([01]?\d)(?:月)?|"
    r"\s*(?:[qQ]([1-4])|第?([一二三四1234])季度))?(?!\d)")
RECENT = re.compile(r"(?:最近|过去|近)\s*(\d{1,3})\s*个?月|\b(?:last|past|most recent)\s+(\d{1,3})\s+months?\b", re.I)
PREFIX = re.compile(r"(?:只看|只统计|仅看|仅限|只考虑|仅统计|限制在|限定在|限于|仅在|"
                    r"\b(?:only(?: in| for)?|during|in|for|within|limit to|restrict to|filtered to))\s*$", re.I)
RESET = re.compile(r"清除(?:全部|所有)?筛选|恢复全部(?:数据)?|回到全部(?:数据)?|看全部数据|取消所有限制|"
                   r"\b(?:clear (?:all )?filters|(?:reset to |show |use )?all data|back to (?:the )?(?:full|entire) dataset|use all data)\b", re.I)
DROP = re.compile(r"(?:排除|剔除|去掉|除去|不考虑|不含|不包括|\b(?:exclude|excluding|without|except|remove|omit))\s*$", re.I)
TOP = re.compile(r"(?:排除|剔除|去掉|不考虑)(?:上轮|上次|之前的|刚才的)?(?:第一名|第一位|冠军|排名第一的商品|销量第一(?:名|的商品|的产品)|它)|"
                 r"\b(?:exclude|excluding|without|remove) (?:the )?(?:(?:current|previous) )?(?:leader|winner|top product|it)\b", re.I)
SINGULAR = re.compile(
    r"它的|这款(?:产品|商品)?的|该(?:产品|商品)的|"
    r"(?:它|这款(?:产品|商品)?|该(?:产品|商品))(?=(?:还|也|会|是否|真的|在)*(?:有|能|赚|亏|卖|盈利|利润|销量|收入|销售))|"
    r"\bit(?=\s+(?:(?:still|also|really)\s+)?(?:profit|unprofit|los|earn|sell|sold|mak|generat|cost|worth))|"
    r"\b(?:its|this product'?s|that product'?s|the winner'?s|the leader'?s)\b", re.I)
# Catch unresolved portions of compound filters after removing only verified spans.
UNBOUND = re.compile(
    r"(?:\d{4}年|\d+日|\d+号|[-/]\d{1,2}\b|[上下]半年|[上下]季度|季度内|季度末|去年|前[一二三四五六七八九十\d]+[名个月天]|"
    r"近[一二三四五六七八九十两]+个?月|过去|最近|以前|以后|至今|大于|小于|超过|低于|高于|不含|不考虑|"
    r"指定|仅在|限定|只考虑|筛选|仅限|仅统计|除外|不包括|介于|之外|以外|[<>≤≥]|"
    r"上周|本周|本年|上年度|前年|明年|前一年|元月|[一二三四五六七八九十]月|[一二三四1-4]季度|"
    r"\b(?:last|this|previous|next)\s+(?:financial |calendar )?(?:year|week|month|quarter)s?\b|"
    r"\b(?:q[1-4]|first|last|next)\s*(?:quarter|week|month|half)s?\b|"
    r"\b(?:until|through|from \d|over \d|more than|greater than|less than|below \d|above \d|"
    r"excluding|restricted to|other than|outside|under \d|in the last|first half|second half|ytd)\b)", re.I)


# Do not consume a known prefix of a longer entity or part of an unresolved list.
_BOUNDARY = re.compile(r"^(?:$|[\s，。,.?？!！:：、]|地区|市场|区域|的|呢|时|后|中|里|产品|商品|销量|销售|利润|收入|营收|"
                       r"哪个|哪款|哪种|谁|还有|为什么|如何|排名|表现|情况|怎么样|按|改为|换成|优先|看)")
_EXTRA = re.compile(r"^[\s，,、]*(?:或|和|与|以及|还有|并且|且|and\b|or\b)"
                    r"(?!\s*(?:why\b|what\b|which\b|how\b|(?:focus on|prioriti[sz]e)\b|排除|只看|改为|为什么|哪|按|优先))", re.I)
_UNKNOWN_REGION = re.compile(r"\bin\s+(?!(?:this|that|the|our|terms|all|each|every|total|general|comparison|particular|order|sales|demand|profit|units|turnover|revenue|volume|price|cost|profitability|quantity|value|future|next)\b)[a-z][\w-]*"
                             r"|在[\u4e00-\u9fff]{1,8}(?:地区|市场|区域)", re.I)


# After grounded subjects have been consumed, a remaining explicitly named
# product is unresolved. Never turn a missing subject into a global ranking.
_UNKNOWN_ITEM = re.compile(
    r"\b(?:is|does|did|was|for|of|about|on|from|only|except|exclude|without|excluding)\s+(?:the\s+)?(?:product|item|sku)\s+"
    r"(?!(?:in|with|by|for|at|and|or|sales|price|profit|margin|cost|demand|revenue|volume|quantity|performance)\b)"
    r"[\w'\x22-]+", re.I)


def _fold(text):
    # Python's Unicode IGNORECASE also matches dotted/dotless I to ASCII i.
    # This is only a cheap negative check. The original regex owns boundaries.
    return text.replace("İ", "i").replace("ı", "i").casefold()


def _leader(prior):
    check(prior and prior["panels"], "live_context")
    focus = prior.get("focus") or prior["planning"]["plan"]
    check(focus["by"] in ("item", "category", "group"), "live_ambiguous")
    inquiry = prior["context"].get("inquiry", {})
    check(not inquiry.get("loss") and len(inquiry.get("goals", {})) < 2, "live_ambiguous")
    first = prior["panels"][0]
    if focus.get("pulse"):
        # A descending or ascending display is not a resolved problem when
        # this report has a gap, a tie or no matching change.
        check(focus.get("subject") is True, "live_ambiguous")
    ranked = ordered(first, focus["order"] == "low")
    names = winners(ranked)
    check(len(names) == 1, "live_ambiguous")
    return focus["by"], names[0]


def _period(result, text):
    dates = list(PERIOD.finditer(text))
    recent = list(RECENT.finditer(text))
    check(len(dates) + len(recent) <= 1, "live_filter")
    if dates:
        hit, = dates
        year, month, quarter, han = hit.groups()
        check(not re.match(r"(?:[a-zA-Z0-9]|\s*(?:[-/]\s*\d|[至到]|第?\d+[天日]))",
                           text[hit.end():]), "live_filter")
        check(not re.search(r"[a-zA-Z]$|\b(?:fiscal|FY|Q[1-4])\s*$", text[:hit.start()], re.I), "live_filter")
        if month:
            check(1 <= int(month) <= 12, "live_filter")
            first = last = int(month)
        elif quarter or han:
            q = int(quarter or han.translate(str.maketrans("一二三四", "1234")))
            first, last = q * 3 - 2, q * 3
        else:
            first, last = 1, 12
        return hit, [f"{year}-{first:02}", f"{year}-{last:02}"]
    if recent:
        hit, = recent
        n = int(hit[1] or hit[2])
        months = sorted({row[0] for p in result["panels"] if p["by"] == "month" for row in p["rows"]})
        check(1 <= n <= len(months), "live_filter")
        years = [int(d[:4]) * 12 + int(d[5:]) for d in months[-n:]]
        check(years[-1] - years[0] == n - 1, "live_filter")
        return hit, [months[-n], months[-1]]
    return None, None


def bind(result, question, prior):
    """Parse a bounded set of explicit changes, inheriting only a verified branch."""
    text = unicodedata.normalize("NFKC", question)
    inherited = prior["context"].get("filters", {}) if prior else {}
    rules = dict(inherited)
    changed = False
    if RESET.search(text):
        rules = {}
        changed = True
        text = RESET.sub(" ", text)
    hit, period = _period(result, text)
    if hit:
        before = text[:hit.start()]
        check(not DROP.search(before) and not re.search(r"(?:从|自|截至|到|早于|晚于|(?:since|before|after|from|through)\b)\s*$", before, re.I), "live_filter")
        rules["period"] = period
        changed = True
        text = PREFIX.sub(" ", before) + " " + text[hit.end():]
    target = TOP.search(text)
    if target:
        dim, name = _leader(prior)
        if "销量" in target[0]:
            check(prior["panels"][0]["metric"] in ("units", "observed_units"), "live_ambiguous")
        check(dim not in rules, "live_ambiguous")
        rules[dim] = ["exclude", name]
        text = text[:target.start()] + " " + text[target.end():]
        changed = True
    if pronoun := SINGULAR.search(text):
        # "Which product sold the most units? Is it losing money?" refers to
        # the explicit rank in this question, even when another turn precedes it.
        local_rank = (product_inquiry.LOSS.search(text[pronoun.end():])
                      and product_inquiry.extrema(text[:pronoun.start()]).keys() == {"units"})
        if not local_rank:
            dim, name = _leader(prior)
            check(dim == "item" and (dim not in rules or rules[dim] == ["include", name]), "live_ambiguous")
            rules[dim] = ["include", name]
            changed = True
        text = SINGULAR.sub(" ", text)
    matched = set()
    labels = {(p["by"], row[0]) for p in candidate_panels(result) if p["by"] in ("item", "group", "category")
              for row in p["rows"] if row[0] and row[0] != "∅"}
    # Never interpret an ambiguous field binding or a guessed name from a prompt.
    by_name = {}
    for dim, name in labels:
        by_name.setdefault(name.casefold(), set()).add((dim, name))
    folded = _fold(text)
    for dim, name in sorted(labels, key=lambda x: -len(x[1])):
        if _fold(name) not in folded:
            continue
        if name.isascii():
            pattern = r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])"
        else:
            pattern = re.escape(name)
        part = re.search(pattern, text, re.I if len(name) > 1 else 0)
        if not part:
            continue
        before = text[:part.start()]
        excluded = DROP.search(before)
        included = PREFIX.search(before)
        if not excluded and not included:
            # "商品A的销量" or "profit for product B" denotes a single subject,
            # even when there is no explicit 'only'. Reject unresolved lists.
            subject = re.search(r"(?:商品|产品|单品|\b(?:product|item|sku)\s+)\s*$", before, re.I)
            if not subject or dim != "item":
                continue
            included = subject
        check(len(by_name[name.casefold()]) == 1 and dim not in matched, "live_ambiguous")
        check(not (dim == "item" and SINGULAR.search(question)), "live_ambiguous")
        tail = text[part.end():]
        check(_BOUNDARY.match(tail) and not _EXTRA.match(tail), "live_filter")
        if dim in rules and excluded:
            check(rules[dim] == ["exclude", name], "live_ambiguous")
        matched.add(dim)
        rules[dim] = ["exclude" if excluded else "include", name]
        text = before[:(excluded or included).start()] + " " + text[part.end():]
        folded = _fold(text)
        changed = True
    check(not re.search(r"(?:产品|商品|单品)\s*[a-zA-Z0-9]|(?:^|[\s，,])[a-zA-Z0-9]+(?:的)?(?:商品|产品|单品)", text),
          "live_filter")
    check(not _UNKNOWN_REGION.search(text) and not _UNKNOWN_ITEM.search(text), "live_filter")
    if changed or prior:
        check(not UNBOUND.search(text), "live_filter")
        try:
            check_scope(result, text)
        except Stop:
            raise Stop("live_filter") from None
    return rules, changed, text


def describe(rules):
    en, zh = [], []
    if "period" in rules:
        first, last = rules["period"]
        period = first if first == last else first + " – " + last
        en.append(period)
        zh.append(period)
    for dim, title, cn in (("group", "Region", "地区"), ("category", "Category", "品类"), ("item", "Product", "商品")):
        if dim in rules:
            op, name = rules[dim]
            en.append(title + (" ≠ " if op == "exclude" else " = ") + name)
            zh.append(cn + ("排除 " if op == "exclude" else "仅限 ") + name)
    return [" · ".join(en), " · ".join(zh)] if en else None


def restore_items(original, rebuilt):
    """Upgrade only in memory. The signed import remains the source of truth."""
    check(all(original[k] == rebuilt[k] for k in ("rows", "sources", "links", "currency", "issues")), "changed")
    check(not oversized_items(rebuilt), "changed")
    # New metrics can be present, but every previously published value and
    # group must still be reproducible, including ties beyond the tenth row.
    panels = {(p["by"], p["metric"]): p for p in candidate_panels(rebuilt)}
    for old in candidate_panels(original):
        full = panels.get((old["by"], old["metric"]))
        check(full and full["groups"] == old["groups"] and full["value"] == old["value"]
              and full["rows"][:len(old["rows"])] == old["rows"], "changed")
    return dict(original, **rebuilt)


def recalculate(path, indexes, preparation, filters):
    """Called in the isolated file worker only. Never approximate via global totals."""
    from .engine import analyze, day
    from .quality import filtered

    sources = {s["index"]: s for s in preparation["sources"]}
    # An empty *internal* scope replays the original authorized selection
    # including the committed cleaning decisions, never all workbook sheets.
    check(isinstance(filters, dict) and set(filters) <= {"period", "group", "item", "category"}, "selection")
    check(set(sources) == set(indexes), "changed")

    def select(rows, index):
        source = sources[index]
        fields = source["fields"]
        check(all(("date" if dim == "period" else dim) in fields for dim in filters), "selection")
        seen = kept = 0
        for n, row, formulas in filtered(rows, index, preparation["excluded"]):
            if n <= source["header"]:
                yield n, row, formulas
                continue
            seen += 1
            if "period" in filters:
                lo, hi = filters["period"]
                month = day(row[fields["date"]]).isoformat()[:7]
                if not lo <= month <= hi:
                    continue
            for dim, spec in filters.items():
                if dim == "period":
                    continue
                value = row[fields[dim]]
                check(value, "selection")
                if (spec[0] == "include") != (value == spec[1]):
                    break
            else:
                kept += 1
                yield n, row, formulas
        check(seen == source["rows"], "changed")
        check(kept > 0, "selection")

    blocked = any("expense_unallocated" in s["fields"] for s in sources.values())
    scoped = analyze(path, indexes, lambda *_: None, row_filter=select, withhold_order_fees=blocked)
    keep = ("rows", "links", "currency", "issues", "sources", "panels", "item_tail", "item_dates_aligned", "recent")
    return {key: scoped[key] for key in keep if key in scoped}
