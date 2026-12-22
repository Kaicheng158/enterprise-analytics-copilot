"""Bind one explicit group selector before decomposing a mixed request."""

from decimal import Decimal
import re

from backend.planning.span_mock import FORECAST_OWNER
from .engine import Cube
from .investigation import extract_group, normalized
from .outlook import annual_inputs
from .objectives import ROLES
from .reader import Stop, check
from .periods import names

POLICY = "group-orders-v3"
ALL = (
    r"(?:(?:all|every|each|both|either)(?: of the)?"
    r" (?:the )?(?:two )?(?:calculations?|computations?|tasks?|questions?|steps?|results?|"
    r"metrics?|objectives?|reports?|analys[ei]s|outputs?|parts?|items?)|both|everything|"
    r"everywhere|anywhere|globally|throughout(?: the (?:analysis|report))?|the (?:entire|whole) (?:analysis|report))"
    r"|(?:以上|上述|前述|上面)(?:的)?(?:两项|所有|全部)?(?:计算|分析|结果|任务|指标)?"
    r"|(?:全部|所有|各项|每项|两项|这两项|两者|两个|每个|整个|全局)"
    r"(?:的)?(?:计算|任务|结果|问题|分析|指标|步骤|部分|报告)?"
)
LOCAL = (rf"(?:(?:only|just) )?(?:this |the )?{FORECAST_OWNER}(?: only| alone)?"
         rf"|(?:仅|只)?(?:在|对|限于|限)?(?:本次|该|此|这次|这个)?{FORECAST_OWNER}(?:时|中|部分|项)?")
DROP = (r"(?:exclude|excluding|omit|remove|skip|leave out|ignore|without|"
        r"(?:do not|don't|never) (?:include|count|use)|(?:use )?all (?:regions|markets) except)"
        r"|(?:不包括|不包含|不计入|不含|不计|排除|剔除|去掉|去除|不要计入|不要包含|忽略|扣除)")
KEEP = r"(?:(?:include|use|count|keep) only|only (?:include|use|count|keep))|(?:只|仅)(?:统计|计入|包含|计算|保留|看)"
SIGNAL = re.compile(rf"(?:{DROP}|{KEEP}|\b(?:except|excluded|omitted|excluding|filter out)\b|除外|过滤)")
PREFIX = r"(?:please |请)?(?:对|在|从|针对|为|for |in |across |from |to )?"
SUFFIX = r"(?:\s*(?:from |for |in |across |on |to |用于|适用于|针对|对|从|在))?"
SEPARATOR = r"[\s,，:：]*(?:(?:都|均|一律|需要|必须|请|中|时|应|要|must |should |please )[\s,，:：]*)*"
REPLACE = re.compile(r"^(?:instead[ ,]+|change to |改为|改成|更正为|换成)")
ACTIONS = [("exclude", DROP), ("include", KEEP)]


# A selector has three slots: a task set, a direction, and a complete
# source argument. Match the roles before interpreting a method name.
ORDERS = rf"(?:(?:the )?(?:{ROLES['ticket']}|order average)|仅(?:{ROLES['ticket']}))"
TARGETS = (("all", ALL), ("forecast", LOCAL), ("orders", ORDERS))
LIMIT = r"(?:limit|restrict|confine)"
BOUNDED = r"(?:limited|restricted|confined)"
ONLY = r"(?:(?:include|use|count|keep|consider) only|only (?:include|use|count|keep|consider))"
PICK = r"(?:(?:只|仅)(?:使用|采用|统计|计入|包含|包括|计算|保留|看|用|考虑)|(?:仅|只)?(?:限定(?:为|在|于)|限制在|限于?))"
SLOT = r"(?P<value>.+?)"
NOUN = r"(?:region|area|market|territory|country|orders?|sales|data|records?|rows?)"
GEOGRAPHY = re.compile(r"\b(?:region|area|market|country|territory|orders?|rows? from|data from)\b|地区|区域|市场|地域|国家")
FILLER = r"(?:please |请)?"
ARGUMENT = re.compile(
    rf"(?:(?:the |only )?(?:(?:{NOUN}) (?:from |in |of )?(?:the )?)?|(?:来自|在))?"
    rf"['\"“”‘’]?@['\"“”‘’]?(?: (?:{NOUN}))?(?:地区|区域|市场|地域|国家)?"
    r"(?:的?(?:数据|订单|记录|销售额))?(?: only| exclusively)?"
)


def inclusion_frames():
    for target, pattern in TARGETS:
        owner = rf"(?:{pattern})"
        # Mandatory active and passive restrictions. A suggestion alone
        # does not authorize selecting a subset.
        for template in (
            rf"{LIMIT} {owner} to {SLOT}",
            rf"{owner} (?:must be|shall be|is|are) {BOUNDED} to {SLOT}",
            rf"(?:将|把){owner}(?:限定|限制)(?:为|在|于){SLOT}",
            rf"限制{owner}(?:(?:仅|只)(?:使用|统计|包含)|[为在于]){SLOT}",
        ):
            yield target, True, re.compile(FILLER + template)
        for template in (
            rf"{PREFIX}{owner}{SEPARATOR}(?:{ONLY}\s+|{PICK}\s*){SLOT}",
            rf"(?:{ONLY}\s+|{PICK}\s*){SLOT}[\s,，]*{SUFFIX}{owner}",
            rf"(?:use|include|count|keep) {SLOT} (?:only|exclusively) (?:for|in) {owner}",
            rf"{owner}{SEPARATOR}(?:use|include|count|keep) {SLOT} (?:only|exclusively)",
        ):
            yield target, False, re.compile(FILLER + template)


INCLUSIONS = tuple(inclusion_frames())


def complete_label(value, group):
    return any(ARGUMENT.fullmatch(value.replace(label, "@", 1))
               for label in names(normalized(group)) if label in value)


def replaceable(value, groups):
    """Only a closed list of names may be replaced by one region."""
    for part in re.split(r"\s+or\s+|或者|或", value):
        part = part.strip()
        if not part:
            return False
        try:
            _, group = extract_group(part, groups)
        except Stop:
            group = None
        if group:
            if not complete_label(part, group):
                return False
        elif not re.fullmatch(r"[\w-]+(?: (?:region|market))?", part):
            return False
    return True


def inclusion(text, groups):
    for target, strict, pattern in INCLUSIONS:
        match = pattern.fullmatch(text)
        if not match:
            continue
        value = match["value"].strip()
        # Only a single full label or an unambiguous alias can bind. Do
        # not trim unparsed predicates or select the first matching label.
        try:
            _, group = extract_group(value, groups)
        except Stop as error:
            if str(error) != "clarify":
                raise
            group = None
            strict = True
        if group and complete_label(value, group):
            return dict(target=target, op="include", group=group)
        if group or strict or GEOGRAPHY.search(value) or target != "forecast":
            check(target != "all", "clarify")
            return dict(target=target, pending=True, sealed=not replaceable(value, groups))
        # "Use only ... for this forecast" may constrain the algorithm.
        # Let the method compiler handle untyped, non-source operands.
    return None


def universal(text):
    return bool(re.search(rf"(?:{ALL})", text)
                and not re.search(r"\bboth (?:forecasts|predictions)\b|所有预测|全部预测",text))


def ownership(text):
    """The placeholder is an observed, unique source value, never a regex."""
    text = re.sub(r"['\"“”‘’]?@['\"“”‘’]?(?:地区|区域|市场)?", "@", text)
    for target, owner in TARGETS:
        for op, verb in ACTIONS:
            action = rf"(?:{verb})\s*(?:the |region |地区)?\s*@"
            if (re.fullmatch(rf"{PREFIX}(?:{owner}){SEPARATOR}{action}",text)
                    or re.fullmatch(rf"(?:please |请)?{action}[\s,，]*{SUFFIX}(?:{owner})",text)):
                return target,op
        if re.fullmatch(rf"(?:请)?(?:将|把)@从(?:{owner})(?:中)?(?:{DROP})",text):
            return target,"exclude"
        if re.fullmatch(rf"@ (?:must |should )?be (?:excluded|omitted) from (?:{owner})",text):
            return target,"exclude"
    return None


def parse(result, clause, *, follow=False):
    text = normalized(clause).strip(" .。?!？！")
    replace = bool(REPLACE.match(text))
    if replace:
        text = REPLACE.sub("",text,count=1).strip()
    groups = {r[1] for r in result.get("cells", ()) if r[1] and r[1] != "∅"}
    from . import exclusion
    negative = exclusion.bind(text,groups,complete_label)
    if negative:
        check("@" not in text and (follow or not replace),"clarify")
        return negative,replace
    rule = inclusion(text, groups)
    if rule:
        check("@" not in text and (follow or not replace), "clarify")
        return rule, replace
    if not SIGNAL.search(text):
        check(not universal(text), "clarify")
        return None
    if not groups and not re.search(ALL,text):
        return None
    check("@" not in text,"clarify")
    _, group = extract_group(text, groups)
    if not group:
        check(not re.search(ALL,text) and not re.search(r"\b(?:calculations?|tasks?)\b|计算范围",text),
              "clarify")
        return None
    owners = set()
    for label in names(normalized(group)):
        if label in text:
            known = ownership(text.replace(label,"@",1))
            if known:
                owners.add(known)
    check(len(owners)==1 and (follow or not replace),"clarify")
    target,op=owners.pop()
    return dict(group=group,op=op,target=target),replace


def check_subjects(result, modifiers):
    """Unclaimed source references cannot be discarded as method failures."""
    if not modifiers:
        return
    groups = {r[1] for r in result.get("cells", ()) if r[1] and r[1] != "∅"}
    for text in modifiers:
        _, group = extract_group(normalized(text), groups)
        check(not group, "clarify")


def split(result, titles):
    rules = []
    tasks = []
    for title in titles:
        # An attached exclusion belongs to the fully parsed forecast head.
        # Never remove trailing method, time or other unconsumed constraints.
        marker = re.search(r"\s+(?:excluding|without)\b|[,，]\s*(?:排除|剔除)", title, re.I)
        if marker and not universal(normalized(title)) and re.search("forecast|预测",title,re.I):
            head = title[:marker.start()].rstrip(" ,，")
            annual_inputs(head.casefold())
            tasks.append(head)
            suffix = title[marker.start():].lstrip(" ,，")
            title = ("仅预测" if "预测" in head else "For the forecast only ") + suffix
        condition = parse(result,title)
        if condition:
            rules.append(condition[0])
        else:
            tasks.append(title)
    check(tasks,"clarify")
    return tasks,rules


def applies(node, target):
    if target == "all":
        return True
    if target == "forecast":
        return bool(node.get("forecast_spec"))
    return bool(re.search(ROLES["ticket"], node["query"], re.I))


def bind(nodes, rules, *, replace=False, follow=False):
    """Resolve task membership before running anything. Never use last-wins."""
    check(any(n.get("forecast_spec") for n in nodes), "clarify")
    assigned = [n.get("region_scope") for n in nodes]
    for rule in rules:
        target = rule["target"]
        if target=="pair":
            check(len(nodes)==2,"clarify")
            target,rule = "all",dict(rule,target="all")
        indices = [i for i, n in enumerate(nodes) if applies(n, target)]
        check(indices, "clarify")
        if target != "all" and len(indices) > 1:
            rule = dict(target=target, pending=True, sealed=True)
        for i in indices:
            old = assigned[i]
            if old and old != rule:
                if follow:
                    check(not old.get("sealed"), "clarify")
                    check(replace or old.get("pending"), "clarify")
                else:
                    check(old["target"] != target or target != "all", "clarify")
                    local = old if target == "all" else rule
                    if old.get("group") == rule.get("group") and old.get("op") == rule.get("op"):
                        assigned[i] = rule if target == "all" else old
                        continue
                    assigned[i] = dict(target=local["target"], pending=True,
                                       sealed=bool(old.get("sealed") or rule.get("sealed")
                                                   or "exclude" in (old.get("op"), rule.get("op"))))
                    continue
            assigned[i] = rule
    return [dict(n, region_scope=scope) for n, scope in zip(nodes, assigned)]


def pending_choices(result, rule):
    if rule.get("sealed"):
        return None
    choices = sorted({x[1] for x in result.get("cells", ()) if x[1] and x[1] != "∅"})
    if 0 < len(choices) <= 200:
        return dict(slot="region", choices=choices)
    return None


def project(result, rule):
    """Build a closed view. Never reuse unrestricted panels or order ratios."""
    cells = result.get("cells", ())
    check(cells and sum(x[3] for x in cells)==result["rows"],"clarify")
    check(all(g and g!="∅" for _,g,_,_ in cells),"clarify")
    groups = {x[1] for x in cells}
    check(rule["group"] in groups,"clarify")
    keep = {g for g in groups if (rule["op"]=="include") == (g==rule["group"])}
    selected = [x for x in cells if x[1] in keep]
    check(selected,"clarify")
    rows = sum(x[3] for x in selected)
    scoped = dict(result, rows=rows, cells=selected, series=[], panels=[], links=0,
                  order_groups=None, issues={})
    parts = result.get("order_groups")
    if not parts:
        return scoped
    gross = {}
    for _, g, values, _ in selected:
        check("gross" in values, "clarify")
        gross[g] = gross.get(g, Decimal(0)) + Decimal(values["gross"])
    cube = Cube()
    for g in sorted(keep):
        bands = parts.get(g,{})
        total = sum(Decimal(a) for a,_ in bands.values())
        if total != gross[g]:
            return scoped
        for band,(amount,n) in bands.items():
            cube.put("orders", "band", band, Decimal(n), count=n)
            cube.put("basket", "band", band, Decimal(amount), Decimal(n), count=n)
    scoped["panels"] = cube.rows()
    return scoped


def evidence(report, rule, view):
    if not rule:
        return report
    scope = dict(rule, rows=view["rows"])
    bands = next((p for p in view["panels"] if p["metric"]=="basket"),None)
    if report["topic"]=="orders" and bands:
        scope["orders"] = sum(r[2] for r in bands["rows"])
    return dict(report,scope=scope,context=dict(report["context"],region_scope=rule))

def unsafe_legacy(root):
    if root.get("scope_policy") == POLICY:
        return False
    nodes = root.get("nodes", [])
    if not any(n.get("forecast_spec") for n in nodes):
        return False
    if any(n.get("region_scope") for n in nodes):
        return True
    # Legacy turns did not record which data each modifier applied to.
    # Keep plain objectives readable, but require a new signed evaluation
    # before reusing mixed reports with unverified qualifiers.
    if len(nodes) > 1 and any((n.get("forecast_spec") or {}).get("constraints") for n in nodes):
        return True
    return any(universal(normalized(q)) or re.search(
        r"\b(?:exclud\w*|omit\w*|except|filter out)\b|排除|剔除|除外", normalized(q))
        for q in root.get("questions", ()))


def revise(result, nodes, text):
    change = parse(result,text,follow=True)
    if not change:
        return None
    rule, replace = change
    return bind(nodes, [rule], replace=replace, follow=True)
