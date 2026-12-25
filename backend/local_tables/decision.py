"""Reconcile a bounded model proposal with explicit criteria and a signed prior turn."""
import re

from .decision_scope import bind, describe, UNBOUND
from .live_evidence import DEMAND, catalog, check_scope, execute
from .ranking import COST_METRICS, check_basis, oversized_items
from .reader import Stop, check

TIME = {"month", "quarter", "year"}
WHY = re.compile(r"为什么|为何|原因|因素|解释|依据|证据|怎么得出|\b(?:why|drivers?|explain\w*|reason\w*|evidence|behind|caus\w*)\b", re.I)
ACTION = re.compile(r"优先|建议|投入|投放|主打|旗舰|开发|值得|策略|推荐|决策|怎么选|"
                    r"\b(?:recommend\w*|invest\w*|prioriti[sz]\w*|priority|flagship|develop\w*|focus|should|strategy)\b", re.I)
LOW = re.compile(r"最低|最少|最差|垫底|最小|\b(?:lowest|fewest|least|smallest|minimum|worst)\b", re.I)
HIGH = re.compile(r"最高|最多|最强|最大|第一名|最佳|\b(?:highest|most|maximum|largest|best)\b", re.I)
REFERENCE = re.compile(r"上次|刚才|之前的|前面那|上轮|这个结果|同样条件|上一个|它们|这两款|那个|第一款|第二款|"
                       r"\b(?:same criteria|the previous|the prior|those two|these two|that result|that one|it instead|them)\b", re.I)
AMBIGUOUS = re.compile(r"另一个|换一个|其他指标|这两个|这两款|另[外一]款|第二款|前两名|第二名|哪个更好|"
                       r"\b(?:another (?:one|metric)|the other one|second best|runner.up|both of them|these two|those two)\b", re.I)
# Only match explicit measure words. Other natural language is left to the model.
CRITERIA = (
    ("margin_pct", r"利润率|毛利率|\b(?:profit )?margin(?: rate)?\b"),
    ("unit_cost", r"单位成本|每件成本|单件成本|\b(?:unit cost|cost per unit)\b"),
    ("profit", r"利润|盈利|赚(?:钱|得最多|的最多)|\b(?:profit(?:ability|s)?|earnings)\b"),
    ("sales", r"销售额|营收|收入|成交额|\b(?:revenue|gmv|turnover|sales (?:amount|value))\b"),
    ("units", r"销量|销售量|销售数量|卖得最多|卖出件数|\b(?:units(?: sold)?|quantity|sales volume|volume)\b"),
    ("score", r"评分|\b(?:rating|ratings|review score)\b"),
    ("return_pct", r"退货率|冲销率|\b(?:reversal|return) rate\b"),
    ("driver_conversion", r"转化率|\bconversion rate\b"),
    ("cost", r"总成本|\btotal costs?\b"),
    ("on_time_pct", r"准时率|\bon.time rate\b"),
)
DIMS = {"item": r"商品|产品|单品|哪款|\b(?:products?|items?|sku)\b",
        "category": r"品类|类别|\bcategor(?:y|ies)\b",
        "group": r"地区|区域|市场|国家|\b(?:regions?|markets?|countries|country)\b",
        "segment": r"客群|客户群|\bsegments?\b",
        "carrier": r"承运商|\bcarriers?\b", "mode": r"运输方式|\bshipping modes?\b"}
POPULAR = re.compile(r"受欢迎|人气|畅销|热销|\bpopular\w*\b", re.I)
DIRECTION = re.compile(r"走势|趋势|变化趋势|按[年月季]|\b(?:trend|monthly|quarterly|yearly|over time)\b", re.I)
UNSUPPORTED = re.compile(r"复购率|留存率|满意度|市场份额|广告回报|客户终身价值|"
                         r"\b(?:retention rate|repeat purchase rate|market share|customer satisfaction|lifetime value|roas)\b", re.I)


def prior_plan(report):
    proof = report.get("planning") or {}
    plan = report.get("focus") or proof.get("plan") or {}
    check(report.get("topic") == "comparison" and proof.get("provider") == "deepseek"
          and proof.get("plan", {}).get("task") in ("compare", "trend", "scope", "refine", "overview")
          and report.get("panels") and plan.get("metric") == report["panels"][0]["metric"]
          and plan.get("by") == report["panels"][0]["by"] and plan.get("order") in ("high", "low"),
          "live_context")
    return plan


def criteria(text):
    masked, matches = text, []
    for key, pattern in CRITERIA:
        for match in list(re.finditer(pattern, masked, re.I)):
            prefix, suffix = masked[:match.start()], masked[match.end():]
            if re.search(r"(?:不看|不考虑|不用|忽略|不要用|而不是|\bnot|\binstead of)\s*$", prefix, re.I):
                continue
            priority = bool(re.search(r"(?:优先(?:考虑)?|换成|换看|改用|改成|改为|主要看|更看重|"
                                      r"\bprioriti[sz]e|\bfocus on|\bswitch to)\s*$", prefix, re.I)
                            or re.match(r"\s*(?:优先|为主|为准|第一|instead|first|as (?:the )?priority)", suffix, re.I))
            matches.append((not priority, match.start(), key))
            masked = prefix + " " * len(match[0]) + suffix
    return list(dict.fromkeys(k for _, _, k in sorted(matches)))


def standalone(text):
    if re.fullmatch(r"[\s?？!！。.]*(?:为什么|为何|为什么是它|为什么推荐它|它呢|why|why so|why that one|what about it|what about that)[\s?？!！。.]*", text, re.I):
        raise Stop("live_context")


def prepare(result, text, prior, rescope):
    """Bind relative requests before spending, and fresh comparisons after routing."""
    check_basis(result, text)
    if prior:
        prior_plan(prior)
    rules, changed, remaining = bind(result, text, prior)
    if AMBIGUOUS.search(remaining) and prior:
        raise Stop("live_ambiguous")
    if not prior and REFERENCE.search(remaining):
        raise Stop("live_context")
    scoped = result
    if rules:
        check(rescope is not None, "live_filter")
        try:
            scoped = rescope(rules)
        except Stop as exc:
            if str(exc) == "selection":
                raise Stop("live_filter") from None
            raise
        check(scoped.get("rows") and scoped["rows"] <= result["rows"], "live_filter")
        if "preparation" in result:
            # File preparation precedes any follow-up filter. Retain the original
            # denominator even when the narrowed rows happen to be complete.
            scoped = dict(scoped, preparation=result["preparation"])
    if scoped["issues"].get("incomplete_cost"):
        known = criteria(remaining)
        check(not known or known[0] not in COST_METRICS, "incomplete_cost")
    if oversized_items(scoped) and not DIRECTION.search(remaining):
        dims = [k for k, pattern in DIMS.items() if re.search(pattern, remaining, re.I)]
        previous_item = prior and prior_plan(prior)["by"] == "item"
        if dims == ["item"] or (not dims and previous_item):
            raise Stop("live_groups")
    return scoped, rules, changed, remaining


def reconcile(result, text, proposal, prior, rules, changed, remaining):
    """Handle a relative plan only when the current request can be grounded."""
    task = proposal["task"]
    if task == "fields":
        raise Stop("live_fields")
    previous = prior_plan(prior) if prior else None
    capabilities = catalog(result)
    known = criteria(remaining)
    why, action = bool(WHY.search(remaining)), bool(ACTION.search(remaining))
    dims = [k for k, pattern in DIMS.items() if re.search(pattern, remaining, re.I)]
    trend = bool(DIRECTION.search(remaining))
    if task in ("scope", "refine"):
        check(previous or changed, "live_scope" if task == "scope" else "live_context")
        # A refusal is not permission to reinterpret an arbitrary new instruction.
        check(changed or (previous and (why or known or action or trend or LOW.search(remaining)
                                        or HIGH.search(remaining) or proposal["metric"] != "none")), "live_ambiguous")
    check(not UNBOUND.search(remaining), "live_filter")
    if prior or changed or rules:
        check_scope(result, remaining)
    check(not UNSUPPORTED.search(remaining), "live_metric")
    explicit = proposal["metric"] != "none"
    if trend:
        by = ("year" if re.search(r"按年|yearly", remaining, re.I) else
              "quarter" if re.search(r"按季|quarterly", remaining, re.I) else "month")
    elif previous and not dims:
        by = previous["by"]
    elif task == "overview" and not dims:
        by = proposal["by"]
    elif len(dims) == 1:
        by = dims[0]
    elif explicit and proposal["by"] != "none":
        by = proposal["by"]
    elif previous:
        by = previous["by"]
    else:
        by = next((d for d in ("item", "category", "group", "month") if d in capabilities), None)
    available = capabilities.get(by, ())
    check(available, "live_metric")
    demand = next((k for k in DEMAND if k in available), None)
    if POPULAR.search(remaining) and demand and known and demand not in known:
        known.append(demand)
    if POPULAR.search(remaining) and not known:
        metric = demand
    elif len(known) == 1:
        metric = known[0]
    elif known:
        # An explicit change of objective wins over secondary cross-checks.
        metric = proposal["metric"] if explicit and proposal["metric"] in known and not action else known[0]
    elif previous and (not explicit or (not dims and (why or changed) and task != "refine")
                       or (why and not action and not dims)):
        metric = previous["metric"]
    elif explicit:
        metric = proposal["metric"]
    else:
        raise Stop("live_metric")
    if metric == "units" and metric not in available:
        metric = demand
    check(metric in available, "live_metric")
    if prior and not known and task == "scope" and not changed:
        check(why or LOW.search(remaining) or HIGH.search(remaining) or trend, "live_ambiguous")
    order = "low" if LOW.search(remaining) else "high" if HIGH.search(remaining) else (
        previous["order"] if previous and metric == previous["metric"] else proposal["order"])
    checks = list(dict.fromkeys([*known, *proposal["checks"]]))
    checks = [m for m in checks if m != metric and not (m in DEMAND and metric in DEMAND)]
    if task == "overview":
        checks.extend(m for m in ("sales", "profit", "units", "margin_pct") if m in available and m != metric)
    plan = dict(task="trend" if by in TIME else "compare", metric=metric, by=by, order=order,
                drivers=proposal["drivers"] or why or task == "overview",
                decision=proposal["decision"] or action or bool(previous and prior["context"].get("decision")
                                                                  and (changed or known)),
                checks=list(dict.fromkeys(checks))[:6])
    scope = describe(rules)
    report = execute(result, text, plan, scope_checked=bool(prior or changed or rules), scope=scope)
    prep = result.get("preparation") or {}
    if prep.get("excluded"):
        q = prep["quality"]
        count = str(q["total"] - sum(q[k] for k in prep["excluded"])) + "/" + str(q["total"])
        kept = [f"Retained {count} rows", f"导入保留 {count} 行"]
        scope = [f"{a} · {b}" for a, b in zip(kept, scope)] if scope else kept
    report["focus"] = dict(by=by, metric=metric, order=order, followup=bool(previous), scope=scope)
    report["context"] = dict(topic="comparison", filters=rules, decision=plan["decision"])
    return report
