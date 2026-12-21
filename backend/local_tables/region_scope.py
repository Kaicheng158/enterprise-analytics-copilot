"""Bind one explicit group selector before decomposing a mixed request."""

from decimal import Decimal
import re

from .engine import Cube
from .investigation import extract_group, normalized
from .outlook import annual_inputs
from .reader import check
from .periods import names

POLICY = "group-orders-v1"
ALL = (
    r"(?:(?:all|every|each|both|either)(?: of the)?"
    r" (?:the )?(?:two )?(?:calculations?|computations?|tasks?|questions?|steps?|results?|"
    r"metrics?|objectives?|reports?|analys[ei]s|outputs?|parts?|items?)|both|everything|"
    r"everywhere|anywhere|globally|throughout(?: the (?:analysis|report))?|the (?:entire|whole) (?:analysis|report))"
    r"|(?:全部|所有|各项|每项|两项|这两项|两者|两个|每个|整个|全局)"
    r"(?:的)?(?:计算|任务|结果|问题|分析|指标|步骤|部分|报告)?"
)
LOCAL = (r"(?:(?:only|just) )?(?:this |the )?(?:forecast|prediction|projection)(?: only| alone)?"
         r"|(?:仅|只)?(?:在|对|限于|限)?(?:本次|该)?预测(?:时|中|部分|项)?")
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


def universal(text):
    return bool(re.search(rf"(?:{ALL})", text)
                and not re.search(r"\bboth (?:forecasts|predictions)\b|所有预测|全部预测",text))


def ownership(text):
    """The placeholder is an observed, unique source value, never a regex."""
    text = re.sub(r"['\"“”‘’]?@['\"“”‘’]?(?:地区|区域|市场)?", "@", text)
    for target, owner in (("all",ALL),("forecast",LOCAL)):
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
    if not SIGNAL.search(text):
        # A universal condition is not a local forecast modifier, even
        # when the particular predicate is unsupported.
        check(not universal(text), "clarify")
        return None
    # Backtests and other method constraints are not source filters.
    groups = {r[1] for r in result.get("cells", ()) if r[1] and r[1] != "∅"}
    if not groups and not re.search(ALL,text):
        return None
    replace = bool(REPLACE.match(text))
    if replace:
        text = REPLACE.sub("",text,count=1)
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
    scope = None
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
            check(scope is None,"clarify")
            scope = condition[0]
        else:
            tasks.append(title)
    check(tasks,"clarify")
    return tasks,scope


def bind(nodes, rule):
    check(any(n.get("forecast_spec") for n in nodes), "clarify")
    return [dict(n, region_scope=rule if rule["target"]=="all" or n.get("forecast_spec") else None)
            for n in nodes]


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
    previous = next((n["region_scope"] for n in nodes if n.get("region_scope")),None)
    check(not previous or previous==rule or replace, "clarify")
    return bind(nodes, rule)
