"""Local-only scope binding for signed Studio comparisons. No provider-supplied filters."""
import re
import unicodedata

from . import product_inquiry
from .dialogue import Dialogue, inherited_market, reference
from .region_scope import ONLY
from .live_evidence import check_scope, ordered, winners
from .periods import ALIASES, names
from .ranking import candidate_panels, oversized_items
from .reader import Stop, check

PERIOD = re.compile(
    r"(?<!\d)((?:19|20)\d\d)(?:年)?(?:"
    r"(?:[-/]|(?<=年))([01]?\d)(?:月)?|"
    r"\s*(?:[qQ]([1-4])|第?([一二三四1234])季度))?(?!\d)")
RECENT = re.compile(r"(?:最近|过去|近)\s*(\d{1,3})\s*个?月|\b(?:last|past|most recent)\s+(\d{1,3})\s+months?\b", re.I)
PREFIX = re.compile(r"(?:只看|只统计|仅看|仅限|只考虑|仅统计|限制在|限定在|限于|仅在|"
                    r"\b(?:only(?: in| for)?|during|in|for|within|limit to|restrict to|filtered to|(?:zoom|focus) in on))\s*$", re.I)
RESET = re.compile(r"清除(?:全部|所有)?筛选|恢复全部(?:数据)?|回到全部(?:数据)?|看全部数据|取消所有限制|"
                   r"\b(?:clear (?:all )?filters|(?:reset to |show |use )?all data|back to (?:the )?(?:full|entire) dataset|use all data)\b", re.I)
DROP = re.compile(r"(?:排除|剔除|去掉|除去|不考虑|不含|不包括|\b(?:exclude|excluding|without|except|remove|omit))\s*$", re.I)
TOP = re.compile(r"(?:排除|剔除|去掉|不考虑)(?:(?:上轮|上次|上一轮|这轮|这一轮|之前|刚才)的?)?"
                 r"(?:第一名|第一位|冠军|上一名|排名第一的商品|销量第一(?:名|的商品|的产品)|它(?!们))(?:以?后|之后)?|"
                 r"\b(?:exclude|excluding|without|remove) (?:the )?(?:(?:current|previous) )?(?:leader|winner|top product|it)\b", re.I)
# These operations are confined to a verified product branch. In particular
# "top two by X" is not necessarily a reference to the preceding ranking.
_PRODUCT_RESET = re.compile(r"(?:恢复|回到)(?:全部|所有)(?:商品|产品)|取消(?:商品|产品)筛选|"
                            r"\b(?:restore|bring back) all (?:products|items)\b|"
                            r"\b(?:undo|clear|remove|reset) (?:(?:the|that|this|my|our) )?(?:product|item|sku) filter\b", re.I)
_UNDO = re.compile(r"(?:撤销|撤回|取消)(?:上次|上一次|上一轮|上轮|最后一次)的?排除|"
                   r"\bundo (?:the )?(?:last|previous) exclusion\b", re.I)
_RANKED_SUBSET = re.compile(
    r"(?:只看|仅看|对比|比较)?(?:上轮|上一轮|刚才|上次)的?(?:排名)?(?P<zh>前两名|第二名)|"
    r"\b(?:(?:only|compare|show|for) )?(?:the )?previous (?P<en>top two|runner[- ]up)\b", re.I)
_EXCLUSIONS = 8
# Never strip the negation from "do not exclude it", or apply only one
# half of an instruction to undo/restore an ambiguous subset.
_NEGATED_EDIT = re.compile(
    r"(?:别|无需|不(?:要|再|用|想|必|应该|需要)?)(?:再|去|把它|改成|改为)?\s*"
    r"(?:排除|取消|清除|去掉|剔除|除去|撤销|撤回|恢复|回到|只看|仅看|仅限|不考虑|不含|不包括|看上轮)|"
    r"\b(?:not|never|don['’]t|shouldn['’]t|without)\s+(?:ever\s+)?"
    r"(?:exclud(?:e|ing)|remov(?:e|ing)|omit|only|restore|clear|undo|compare|restrict|filter|bring back)\b", re.I)


def check_edit(text):
    check(not _NEGATED_EDIT.search(unicodedata.normalize("NFKC", text)), "live_ambiguous")


EXPLAIN_CHOICE = re.compile(
    r"(?:为什么|为何).{0,8}(?:选|推|卖|保留|看好|看重)(?:择|荐)?它|为什么是它|"
    r"\bwhy (?:\w+ ){0,3}(?:choose|recommend|prefer|pick|sell) (?:it|that one)\b|"
    r"它(?:的|有(?:什么|哪些)?)?(?:风险|隐患)|\bits (?:risks?|downsides?|pitfalls?)\b", re.I)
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
_REGION_PREFIX = re.compile(r"(?:那|换到|换成|改到|改看|改成|如果看|在|"
                            rf"\b(?:{ONLY})(?: the)?|"
                            r"\b(?:(?:what about|how about|switch to)(?: the)?|(?:only )?(?:in|for) the))\s*$", re.I)
_REGION_SUFFIX = re.compile(r"^(?:市场|区域|地区|\s+(?:region|market)\b)", re.I)
_REGION_FRAGMENT = re.compile(r"(?:市场|区域|地区|\s+(?:region|market))?呢?[\s?.!。！]*", re.I)
# Reject a known geographical alias even when it is absent from this dataset.
# One-character aliases overlap ordinary words and are never inferred.
_PLACE = re.compile("|".join(r"(?<![A-Za-z0-9_])" + re.escape(word) + r"(?![A-Za-z0-9_])"
                             if word.isascii() else word
                             for family in ALIASES for word in family.split("|") if len(word) > 1), re.I)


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


def _region_selector(text, part, prior):
    before = text[:part.start()]
    if prior and not before.strip() and _REGION_FRAGMENT.fullmatch(text[part.end():]):
        return re.fullmatch(r"\s*", before)
    return _REGION_PREFIX.search(before)


def _additional_operand(tail):
    """Separate a list of entities from coordinated operations on a metric.

    No operand is erased. Non-metric text must still pass the residual
    entity checks; a bare conjunction cannot grant a wider scope.
    """
    if not _EXTRA.match(tail):
        return False
    from .decision import CRITERIA
    start = re.match(r"^[\s,]*and\s+(?:then\s+)?"
                     r"(?:use|rank by|order by|sort by|switch to|change to|go by|compare|look at|"
                     r"measure by|judge by|consider|count|check|show|review|assess)\s+"
                     r"(?:(?:the|reported|total|estimated)\s+)?", tail, re.I)
    if not start:
        return True
    return not any(re.match(pattern, tail[start.end():], re.I) for _, pattern in CRITERIA)


def _leader(prior):
    check(prior and prior["panels"], "live_context")
    focus = prior.get("focus") or prior["planning"]["plan"]
    check(focus["by"] in ("item", "category", "group"), "live_ambiguous")
    inquiry = prior["context"].get("inquiry", {})
    check(not inquiry.get("loss") and len(inquiry.get("goals", {})) < 2, "live_ambiguous")
    first = prior["panels"][0]
    if first["groups"] > len(first["rows"]):
        preview = first.get("ranking", {})
        check(preview.get("ties") == 1 and preview.get("order") == focus["order"], "live_ambiguous")
    if focus.get("pulse"):
        # A descending or ascending display is not a resolved problem when
        # this report has a gap, a tie or no matching change.
        check(focus.get("subject") is True, "live_ambiguous")
    ranked = ordered(first, focus["order"] == "low")
    names = winners(ranked)
    check(len(names) == 1, "live_ambiguous")
    return focus["by"], names[0]


def _ranked_items(prior, match):
    dim, first = _leader(prior)
    focus = prior.get("focus") or prior["planning"]["plan"]
    check(dim == "item" and not focus.get("pulse"), "live_ambiguous")
    panel = prior["panels"][0]
    rows = ordered(panel, focus["order"] == "low")
    # A unique second place requires either the full table or sight of the
    # third value in a verified sorted prefix. Never break a tie by row order.
    check(len(rows) >= min(3, panel["groups"]) and len(rows) >= 2
          and len(winners(rows[1:])) == 1, "live_ambiguous")
    pair = (match["zh"] or match["en"]).lower() in ("前两名", "top two")
    return ["include", *([first] if pair else []), rows[1][0]]


def _edit_items(text, rules, prior):
    edits = [m for op in (_PRODUCT_RESET, _UNDO, _RANKED_SUBSET) for m in op.finditer(text)]
    if not edits:
        return text, False
    check(prior, "live_context")
    check(len(edits) == 1 and not TOP.search(text), "live_ambiguous")
    edit, = edits
    before, after = text[:edit.start()], text[edit.end():]
    check(not RESET.search(before + " " + after), "live_ambiguous")
    # Grammatical roles: operation, dimension, then a new ranking clause.
    # A list of names or a second unrelated filter is not a continuation.
    resume = re.match(r"\s*[,;]?\s*and\s+(?:then\s+)?(?:rank|compare|show|sort|order)\s+"
                      r"(?:(?:the|our)\s+)?(?:(?:all|full|whole|entire)\s+)?"
                      r"(?:products|items|skus|catalog(?:ue)?|range|assortment)\s+by\b", after, re.I)
    check(not DROP.search(before) and (not _EXTRA.match(after) or
          (edit.re == _PRODUCT_RESET and resume)), "live_filter")
    previous = rules.get("item")
    if edit.re == _RANKED_SUBSET:
        rules["item"] = _ranked_items(prior, edit)
    else:
        check(previous and (edit.re == _PRODUCT_RESET or previous[0] == "exclude"), "live_ambiguous")
        if edit.re == _UNDO and len(previous) > 2:
            rules["item"] = previous[:-1]
        else:
            rules.pop("item")
    return before + " " + after, True


_SAME_PERIOD = re.compile(
    r"(?P<year>(?:这|那|同|该)一?年(?:度)?|当年|\b(?:that|(?:the )?same) year\b)|"
    r"(?P<month>(?:这|那|同|该)个?月(?:份)?|\b(?:that|(?:the )?same) month\b)|"
    r"(?P<quarter>(?:这|那|同|该)个?季度|\b(?:that|(?:the )?same) quarter\b)|"
    r"(?P<period>(?:这|那|同)段时间|\b(?:that|(?:the )?same) period\b)", re.I)


def _inherit_period(text, rules):
    """Resolve a calendar reference only against a matching signed interval."""
    refs = list(_SAME_PERIOD.finditer(text))
    if not refs:
        return text
    check(len(refs) == 1 and "period" in rules and not (PERIOD.search(text) or RECENT.search(text)),
          "live_filter")
    ref, = refs
    lo, hi = rules["period"]
    if ref.lastgroup != "period":
        span = {"month": 1, "quarter": 3, "year": 12}[ref.lastgroup]
        first, last = int(lo[5:]), int(hi[5:])
        check(lo[:4] == hi[:4] and last - first + 1 == span and last % span == 0, "live_filter")
    before = text[:ref.start()]
    check(not DROP.search(before), "live_filter")
    return PREFIX.sub(" ", before) + " " + text[ref.end():]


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


def _resolve_prepositions(text, prior):
    """Classify relations after consuming known entities, before testing leftovers.

    A preposition can introduce a measure, an action or a restriction.
    Remove only its grammatical marker, leaving every entity, negation and
    numeric token subject to the original residual scope checks.
    """
    from .decision import CRITERIA, RISK, WHY

    def measure(match):
        tail = text[match.end():]
        if any(re.match(pattern, tail, re.I) for _, pattern in CRITERIA):
            return " "
        return match[0]

    text = re.sub(r"\bin\s+", measure, text, flags=re.I)
    if prior and (RISK.search(text) or WHY.search(text)):
        # A verb acting on a unique prior subject does not select a date.
        # Bare time bounds, calendar names and unresolved objects still stop.
        def action(match):
            _leader(prior)
            return " "
        text = re.sub(r"\b(?:before|after)\s+(?=[a-z]{2,}ing\s+(?:it|this (?:item|product)|that (?:item|product))\b)",
                      action, text, flags=re.I)
    return text


def bind(result, question, prior):
    """Parse a bounded set of explicit changes, inheriting only a verified branch."""
    check_edit(question)
    text = unicodedata.normalize("NFKC", question)
    inherited = prior["context"].get("filters", {}) if prior else {}
    rules = dict(inherited)
    text, item_edit = _edit_items(text, rules, prior)
    text, region_ref = inherited_market(text, rules)
    changed = item_edit or region_ref
    if RESET.search(text):
        check(not region_ref, "live_filter")
        rules = {}
        changed = True
        text = RESET.sub(" ", text)
    text = _inherit_period(text, rules)
    hit, period = _period(result, text)
    if hit:
        before = text[:hit.start()]
        check(not DROP.search(before) and not re.search(r"(?:从|自|截至|到|早于|晚于|(?:since|before|after|from|through)\b)\s*$", before, re.I), "live_filter")
        rules["period"] = period
        changed = True
        # Trailing exclusivity belongs to the date only at a clause
        # boundary. Never consume the start of another predicate.
        tail = re.sub(r"^\s+only(?=\s*(?:$|[.?!,;]))", " ", text[hit.end():], flags=re.I)
        text = PREFIX.sub(" ", before) + " " + tail
    if (prior or {}).get("focus", {}).get("by") == "item":
        # Only replace the direct object of an exclusion operator. The
        # existing _leader guard still checks identity, ties and coverage.
        def referent(part):
            if DROP.search(text[:part.start()]) and re.match(
                    r"^[\s,.:;!?]*(?:(?:and|then|which|what|how|rank|compare|show)\b|$)",
                    text[part.end():], re.I):
                return "it"
            return part[0]
        text = re.sub(reference("item"), referent, text, flags=re.I)
    target = TOP.search(text)
    if target:
        dim, name = _leader(prior)
        check(not TOP.search(text, target.end()), "live_ambiguous")
        tail = text[target.end():]
        continuation = re.match(
            r"^[\s,]*(?:and|then)\s+(?:then\s+)?(?:rank|compare|show|sort|order)\s+"
            r"(?:the\s+)?(?:rest|remaining (?:items|products)|others)\s+by\b", tail, re.I)
        check(not _EXTRA.match(tail) or continuation, "live_filter")
        if "销量" in target[0]:
            check(prior["panels"][0]["metric"] in ("units", "observed_units"), "live_ambiguous")
        if dim in rules:
            previous = rules[dim]
            check(dim == "item" and previous[0] == "exclude" and name not in previous[1:]
                  and len(previous) <= _EXCLUSIONS, "live_ambiguous")
            rules[dim] = [*previous, name]
        else:
            rules[dim] = ["exclude", name]
        item_edit = dim == "item"
        text = text[:target.start()] + " " + text[target.end():]
        changed = True
    matched = {"group"} if region_ref else set()
    labels = {(p["by"], row[0]) for p in candidate_panels(result) if p["by"] in ("item", "group", "category")
              for row in p["rows"] if row[0] and row[0] != "∅"}
    # Never interpret an ambiguous field binding or a guessed name from a prompt.
    by_name = {}
    labels_for_aliases = set()
    for dim, name in labels:
        for label in names(name.casefold()) if dim == "group" else (name.casefold(),):
            by_name.setdefault(label, set()).add((dim, name))
            if label != name.casefold():
                labels_for_aliases.add((dim, label))
    folded = _fold(text)
    for dim, name in sorted(labels | labels_for_aliases, key=lambda x: (-len(x[1]), x)):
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
        if dim == "group" and not included and not excluded:
            included = _region_selector(text, part, prior)
        if not excluded and not included:
            # "商品A的销量" or "profit for product B" denotes a single subject,
            # even when there is no explicit 'only'. Reject unresolved lists.
            subject = re.search(r"(?:商品|产品|单品|(?:我)?(?:是指|指的是|想问)|\b(?:product|item|sku|I mean)\s+)\s*$", before, re.I)
            if not subject or dim != "item":
                continue
            included = subject
        check(len(by_name[name.casefold()]) == 1 and dim not in matched, "live_ambiguous")
        (_, name), = by_name[name.casefold()]
        if dim == "item" and SINGULAR.search(text):
            # A unique overt subject can introduce a pronoun, never resolve
            # backwards over an earlier referent or an exclusion.
            check(included and not excluded and not SINGULAR.search(before)
                  and not EXPLAIN_CHOICE.search(text) and not item_edit, "live_ambiguous")
            tail = text[part.end():]
            check(not re.search(r"另|其他|上轮|之前|\b(?:other|another|prior|previous)\b", tail, re.I),
                  "live_ambiguous")
            text = text[:part.end()] + SINGULAR.sub(" ", tail)
        check(not (item_edit and dim == "item"), "live_ambiguous")
        tail = text[part.end():]
        if dim == "group":
            tail = _REGION_SUFFIX.sub("", tail)
        check(_BOUNDARY.match(tail) and not _additional_operand(tail), "live_filter")
        if dim in rules and excluded:
            check(rules[dim] == ["exclude", name], "live_ambiguous")
        matched.add(dim)
        rules[dim] = ["exclude" if excluded else "include", name]
        text = before[:(excluded or included).start()] + " " + tail
        folded = _fold(text)
        changed = True
    if prior and EXPLAIN_CHOICE.search(text):
        # Explaining the choice requires the same comparison, not a new
        # single-row scope. Still reject a tied or unresolved antecedent.
        _leader(prior)
        text = EXPLAIN_CHOICE.sub(lambda m: re.sub(r"它(?:的)?|\bits\b", "", m[0], flags=re.I), text)
    if prior and SINGULAR.search(text) and Dialogue.recover(prior).reviews_choice(text):
        _leader(prior)
        text = SINGULAR.sub(" ", text)
    if pronoun := SINGULAR.search(text):
        # "Which product sold the most units? Is it losing money?" refers to
        # the explicit rank in this question, even when another turn precedes it.
        local_rank = (product_inquiry.LOSS.search(text[pronoun.end():])
                      and product_inquiry.extrema(text[:pronoun.start()]).keys() == {"units"})
        if not local_rank:
            dim, name = _leader(prior)
            check(dim == "item" and not item_edit and (dim not in rules or
                  (rules[dim][0] == "include") == (name in rules[dim][1:])), "live_ambiguous")
            rules[dim] = ["include", name]
            changed = True
        text = SINGULAR.sub(" ", text)
    check(not re.search(r"(?:产品|商品|单品)\s*[a-zA-Z0-9]|(?:^|[\s，,])[a-zA-Z0-9]+(?:的)?(?:商品|产品|单品)", text),
          "live_filter")
    text = _resolve_prepositions(text, prior)
    check(not _UNKNOWN_REGION.search(text) and not _UNKNOWN_ITEM.search(text), "live_filter")
    check(not any(_region_selector(text, part, prior) for part in _PLACE.finditer(text)), "live_filter")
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
            op, *values = rules[dim]
            name = ", ".join(values)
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


def recalculate(path, indexes, preparation, filters, *, replay=None):
    """Called in the isolated file worker only. Never approximate via global totals."""
    from .engine import Workbook, analyze, day
    from .quality import filtered

    sources = {s["index"]: s for s in preparation["sources"]}
    # An empty *internal* scope replays the original authorized selection
    # including the committed cleaning decisions, never all workbook sheets.
    check(isinstance(filters, dict) and set(filters) <= {"period", "group", "item", "category"}, "selection")
    selected = {}
    for dim, spec in filters.items():
        check(isinstance(spec, list) and len(spec) >= 2 and all(type(v) is str and v for v in spec), "selection")
        if dim == "period":
            check(len(spec) == 2 and spec[0] <= spec[1] and
                  all(re.fullmatch(r"(?:19|20)\d{2}-(?:0[1-9]|1[0-2])", v) for v in spec), "selection")
        else:
            maximum = (2 if spec[0] == "include" else _EXCLUSIONS) if dim == "item" else 1
            check(spec[0] in ("include", "exclude") and len(spec)-1 <= maximum
                  and len(set(spec[1:])) == len(spec)-1, "selection")
            selected[dim] = (spec[0] == "include", frozenset(spec[1:]))
    check(set(sources) == set(indexes), "changed")

    def select(rows, index, *, prepared=False):
        source = sources[index]
        fields = source["fields"]
        check(all(("date" if dim == "period" else dim) in fields for dim in filters), "selection")
        seen = kept = 0
        verified = rows if prepared else filtered(rows, index, preparation["excluded"])
        for n, row, formulas in verified:
            if n <= source["header"]:
                yield n, row, formulas
                continue
            seen += 1
            if "period" in filters:
                lo, hi = filters["period"]
                month = day(row[fields["date"]]).isoformat()[:7]
                if not lo <= month <= hi:
                    continue
            # Conjunction is commutative. An unrelated row can be ruled
            # out even if another predicate is unknown, but a possible
            # match must never be silently dropped or treated as verified.
            unknown = False
            for dim, (include, names) in selected.items():
                value = row[fields[dim]]
                if not value:
                    unknown = True
                elif include != (value in names):
                    break
            else:
                check(not unknown, "selection")
                kept += 1
                yield n, row, formulas
        check(seen == source["rows"], "changed")
        check(kept > 0, "selection")

    blocked = any("expense_unallocated" in s["fields"] for s in sources.values())
    if replay is None:
        scoped = analyze(path, indexes, lambda *_: None, row_filter=select, withhold_order_fees=blocked)
    else:
        # Only the import worker's committed, single-table stream may skip the
        # original quality pass. Preserve the same selector and aggregation.
        check(len(indexes) == len(sources) == 1, "changed")
        index, = indexes
        book = Workbook()
        book.add(index, sources[index]["encoding"], select(replay, index, prepared=True),
                 prepared=True, withhold_order_fees=blocked)
        scoped = book.finish(lambda *_: None)
        check(scoped["sources"][0]["fields"] == sources[index]["fields"], "changed")
    keep = ("rows", "links", "currency", "issues", "sources", "panels", "item_tail", "item_dates_aligned", "recent")
    return {key: scoped[key] for key in keep if key in scoped}
