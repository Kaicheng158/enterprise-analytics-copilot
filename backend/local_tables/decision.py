"""Reconcile a bounded model proposal with explicit criteria and a signed prior turn."""
import re

from . import product_inquiry as inquiry
from .decision_scope import bind, check_edit, describe, UNBOUND
from .live_evidence import DEMAND, catalog, check_scope, execute, ordered, rank_transition, winners
from .ranking import COST_METRICS, bound_report, check_basis, cost_blocker, limits_for, oversized_items
from .reader import Stop, check
from .dialogue import Dialogue
from .perspectives import corroborate
from .forecast_guidance import is_guidance
from .investigation_v8 import investigate as investigate_choices

TIME = {"month", "quarter", "year"}
WHY = re.compile(r"为什么|为何|原因|因素|解释|依据|证据|怎么得出|\b(?:why|drivers?|explain\w*|reason\w*|evidence|behind|caus\w*)\b", re.I)
RISK = re.compile(r"风险|隐患|注意什么|谨慎|需要核实|需要复核|可靠吗|稳妥吗|值得信赖吗|"
                  r"\b(?:risks?|pitfalls?|downsides?|caveats?|watch out for|robust|reliable|red flags?)\b", re.I)
ACTION = re.compile(r"优先|建议|投入|投放|主推|主打|选哪款|重点发展|加大投入|旗舰|开发|值得|策略|推荐|决策|怎么选|"
                    r"继续(?:卖|售卖|销售)|下一步|接下来怎么做|怎么处理|\b(?:keep selling|continue (?:selling|to sell)|next steps?|what next)\b|"
                    r"\b(?:recommend\w*|invest\w*|prioriti[sz]\w*|priority|flagship|develop\w*|focus|should|strategy)\b", re.I)
LOW = re.compile(r"最低|最少|最差|垫底|最小|最便宜|\b(?:lowest|fewest|least|smallest|minimum|worst|cheapest)\b", re.I)
HIGH = re.compile(r"最高|最多|最强|最大|第一名|最佳|最好|最贵|\b(?:highest|most|maximum|largest|best)\b", re.I)
REFERENCE = re.compile(r"上次|刚才|之前的|前面那|上轮|这个结果|同样条件|上一个|它们|这两款|那个|第一款|第二款|"
                       r"\b(?:same criteria|the previous|the prior|those two|these two|that result|that one|it instead|them)\b", re.I)
AMBIGUOUS = re.compile(r"另一个|换一个|其他指标|这两个|这两款|另[外一]款|第二款|前两名|第二名|哪个更好|"
                       r"\b(?:another (?:one|metric)|the other one|second best|runner.up|both of them|these two|those two)\b", re.I)
# Only match explicit measure words. Other natural language is left to the model.
CRITERIA = (
    ("margin_pct", r"利润率|毛利率|\b(?:profit )?margin(?: rate)?\b"),
    ("real_price", r"加权成交价|成交价|实际售价|最便宜|最贵|价格(?=最高|最低)|"
                   r"\b(?:weighted selling price|selling price|cheapest|most expensive|(?:highest|lowest) price)\b"),
    ("list_price", r"标价|原价|\blist price\b"),
    ("discount_pct", r"折扣(?!后(?:的)?(?:销售额|成交额|营收|收入))率?|打折幅度|\b(?:effective )?discount(?: rate)?\b"),
    ("unit_cost", r"单位成本|每件成本|单件成本|\b(?:unit cost|cost per unit)\b"),
    ("profit", r"利润|盈利|赚(?:钱|得最多|的最多|了?多少)|\b(?:profit(?:ability|able|s)?|earnings)\b"),
    ("financial", inquiry.FINANCIAL),
    ("net", inquiry.NET),
    ("gross", inquiry.GROSS),
    ("sales", r"销售额|营业额|营收|收入|成交额|\b(?:revenue|gmv|turnover|sales(?!\s+volume\b))\b"),
    ("units", r"销量|销售量|销售数量|卖得最多|卖出件数|\b(?:units(?: sold)?|quantity|sales volume|volume)\b"),
    ("score", r"评分|\b(?:rating|ratings|review score)\b"),
    ("return_pct", r"退货率|冲销率|\b(?:reversal|return) rate\b"),
    ("returns", r"冲销(?:金额|额)|\breversal amounts?\b"),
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
                         r"收益率|回报率|投资(?:收益|回报)|净收益|每件收益|单件收益|"
                         r"\b(?:roi|return on (?:investment|capital|assets)|rate of return|net earnings)\b|"
                         r"\b(?:retention rate|repeat purchase rate|market share|customer satisfaction|lifetime value|roas)\b", re.I)


def prior_plan(report, *, local=False):
    proof = report.get("planning") or {}
    plan = report.get("focus") or proof.get("plan") or {}
    if local:
        check(plan.get("local") is True and not proof and plan.get("by") == "item", "live_context")
    else:
        task = proof.get("plan", {}).get("task")
        change = task in ("pulse", "stability") and plan.get("pulse") in ("gap", "fortnight", "snapshot")
        check(not plan.get("local") and proof.get("provider") == "deepseek"
              and (change or task in ("compare", "trend", "scope", "refine", "overview")),
              "live_context")
    check(report.get("topic") == "comparison"
          and report.get("panels") and plan.get("metric") == report["panels"][0]["metric"]
          and plan.get("by") == report["panels"][0]["by"] and plan.get("order") in ("high", "low"),
          "live_context")
    return plan


def criteria(text, *, priority_only=False):
    masked, matches = text, []
    for key, pattern in CRITERIA:
        for match in list(re.finditer(pattern, masked, re.I)):
            prefix, suffix = masked[:match.start()], masked[match.end():]
            if re.search(r"(?:不看|不考虑|不用|忽略|不要用|而不是|\bnot|\binstead of)\s*$", prefix, re.I):
                continue
            priority = bool(re.search(r"(?:优先(?:考虑|看)?|换成|换看|改用|改成|改为|改按|主要看|更看重|更关心|更在意|"
                                      r"\bprioriti[sz]e|\bfocus on|\bswitch to|\bcare more about)\s*$", prefix, re.I)
                            or re.match(r"\s*(?:优先|为主|为准|第一|instead|first|as (?:the )?priority)", suffix, re.I))
            matches.append((not priority, match.start(), key))
            masked = prefix + " " * len(match[0]) + suffix
    return list(dict.fromkeys(k for secondary, _, k in sorted(matches) if not priority_only or not secondary))


def standalone(text):
    check_edit(text)
    if re.fullmatch(r"[\s?？!！。.]*(?:为什么|为何|为什么是它|为什么推荐它|它呢|why|why so|why that one|what about it|what about that)[\s?？!！。.]*", text, re.I):
        raise Stop("live_context")


def missing_profit(measures, known):
    """Only product sales data can produce this specific recovery hint."""
    return ("profit" not in measures and ("sales" in measures or "net" in measures)
            and bool(known) and (known[0] in ("profit", "margin_pct")
                                 or ("financial" in known and "profit" in known)))


def prepare(result, text, prior, rescope, *, local=False):
    """Bind relative requests before spending, and fresh comparisons after routing."""
    check_basis(result, text)
    frame = Dialogue.recover(prior)
    if prior and not is_guidance(prior):
        prior_plan(prior, local=local)
    # Bind filters against the request after removing only explicit, negated
    # objective phrases. Filters and accounting qualifiers remain in force.
    rules, changed, remaining = bind(result, inquiry.positive_goals(text), frame.binding_parent(prior))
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
    known = criteria(remaining)
    if issue := cost_blocker(scoped):
        check(not known or known[0] not in COST_METRICS, issue)
    elif not (prior or {}).get("focus", {}).get("pulse") and missing_profit(catalog(scoped).get("item", ()), known):
        raise Stop("incomplete_cost")
    if oversized_items(scoped) and not DIRECTION.search(remaining):
        dims = [k for k, pattern in DIMS.items() if re.search(pattern, remaining, re.I)]
        previous_item = frame.dimension == "item"
        if dims == ["item"] or (not dims and previous_item):
            raise Stop("live_groups")
    return scoped, rules, changed, remaining


def reconcile(result, text, proposal, prior, rules, changed, remaining, *, local=False):
    """Handle a relative plan only when the current request can be grounded."""
    task = proposal["task"]
    if task == "fields":
        raise Stop("live_fields")
    frame = Dialogue.recover(prior)
    previous = prior_plan(prior, local=local) if prior and not is_guidance(prior) else None
    capabilities = catalog(result)
    known = criteria(remaining)
    risk = bool(RISK.search(remaining))
    why, action = risk or bool(WHY.search(remaining)), bool(ACTION.search(remaining))
    dims = [k for k, pattern in DIMS.items() if re.search(pattern, remaining, re.I)]
    trend = bool(DIRECTION.search(remaining))
    if task in ("scope", "refine"):
        transfer = is_guidance(prior) and bool(known or inquiry.extrema(remaining)) and bool(dims or trend)
        check(previous or changed or transfer, "live_scope" if task == "scope" else "live_context")
        # A refusal is not permission to reinterpret an arbitrary new instruction.
        check(transfer or changed or (previous and (why or known or action or trend
                                        or (task == "refine" and (proposal["drivers"] or proposal["decision"]))
                                        or LOW.search(remaining)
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
        if task == "trend" and explicit and not (why or changed):
            by = proposal["by"]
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
    if task == "refine" and not local:
        check(proposal["by"] in ("none", by) and set(proposal["checks"]) <= set(available), "live_plan")
    demand = next((k for k in DEMAND if k in available), None)
    item = by == "item"
    goals = inquiry.extrema(remaining) if item else {}
    # Resolve only the broad question. Explicit profit cannot be substituted
    # by a revenue proxy, nor can gross sales silently replace net amounts.
    basis = None
    broad = "financial" in known
    if broad:
        check(item and not re.search(r"还是|或者|\bor\b", remaining, re.I), "live_ambiguous")
        basis = next((m for m in ("profit", "net", "sales") if m in available
                      and not (m == "profit" and cost_blocker(result))), None)
        check(basis, "live_metric")
    elif "sales" in known and not re.search(r"gmv|退款|退货|refund", remaining, re.I):
        resolved = frame.sales(available)
        if resolved != "sales":
            basis = resolved
    if basis:
        objective = "financial" if broad else "sales"
        known = list(dict.fromkeys(basis if k == objective else k for k in known))
        if objective in goals:
            check(basis not in goals or goals[basis] == goals[objective], "live_ambiguous")
            goals = {basis if k == objective else k: v for k, v in goals.items()}
    price = item and bool(inquiry.PRICE.search(remaining))
    season = item and bool(inquiry.SEASON.search(remaining))
    loss = item and bool(inquiry.LOSS.search(remaining))
    independent = False
    if item and inquiry.separate(remaining):
        goals = inquiry.individual_orders(remaining, known, goals)
        independent = len(goals) > 1
    requests_demand = item and (price or season or loss or inquiry.DEMAND_WORD.search(remaining))
    # Scope-only follow-ups repeat the checks on fresh data. A changed objective
    # starts a new investigation, without reviving an earlier recommendation.
    if previous and item and not (known or requests_demand or action or LOW.search(remaining) or HIGH.search(remaining)):
        saved = prior["context"].get("inquiry", {})
        if saved:
            goals = saved.get("goals", {})
            independent = saved.get("independent", False)
            price, season, loss = (saved.get(k, False) for k in ("price", "season", "loss"))
            requests_demand = price or season or loss
    if goals and "units" in goals and demand == "observed_units":
        goals = {demand if k == "units" else k: v for k, v in goals.items()}
    if loss:
        check(not goals.keys() - set(DEMAND), "live_ambiguous")
    if len(goals) > 1:
        check(not re.search(r"或者|还是|\bor\b", remaining, re.I), "live_ambiguous")
        known = list(goals)
    if POPULAR.search(remaining) and demand and known and demand not in known:
        known.append(demand)
    if len(goals) > 1:
        metric = next(iter(goals))
    elif (loss and not goals and rules.get("item", [])[:1] == ["include"] and "profit" in available
          and not limits_for(result, "item")
          and not any(result["issues"].get(k) for k in ("price_gap", "cost_gap", "volume_gap"))):
        # A question about one identified product needs its amount first,
        # not a sales leaderboard. Retain the same evidence holds as the loss check.
        metric = "profit"
    elif requests_demand and (loss or not known):
        metric = demand
    elif POPULAR.search(remaining) and not known:
        metric = demand
    elif len(known) == 1:
        metric = known[0]
    elif known:
        # An explicit change of objective wins over secondary cross-checks.
        suggested = explicit and proposal["metric"] in known and not action and not criteria(remaining, priority_only=True)
        metric = proposal["metric"] if suggested else known[0]
    elif previous and (not explicit or (not dims and (changed or why or action))):
        metric = previous["metric"]
    elif explicit:
        metric = proposal["metric"]
    else:
        raise Stop("live_metric")
    if metric == "units" and metric not in available:
        metric = demand
    check(metric in available, "live_metric")
    financial = broad and metric == basis
    if item and previous and not known and metric == previous["metric"]:
        financial = prior["context"].get("financial", False)
    if prior and not known and task == "scope" and not changed:
        check(why or LOW.search(remaining) or HIGH.search(remaining) or trend, "live_ambiguous")
    order = "low" if LOW.search(remaining) else "high" if HIGH.search(remaining) else (
        previous["order"] if previous and metric == previous["metric"] else proposal["order"])
    if item:
        if LOW.search(remaining) and HIGH.search(remaining) and len(goals) < 2:
            raise Stop("live_ambiguous")
        order = goals.get(metric, "high" if loss or (requests_demand and not LOW.search(remaining)) else order)
    checks = list(dict.fromkeys([*goals, *known, *proposal["checks"]]))
    if item and (loss or price or season or action or why or proposal["decision"]):
        checks = list(dict.fromkeys([*goals, *(m for m in (demand, "profit") if m in available), *checks]))
    transaction = item and {"net", "gross", "returns"} <= set(available)
    if transaction and (action or why or task == "overview" or proposal["decision"] or proposal["drivers"] or metric in ("net", "gross", "returns")
                        or (previous and prior["context"].get("decision"))):
        # Recheck the turnover leader against cancellations and unit demand.
        # The model sees no history and may propose an empty refine.checks.
        checks = [*goals, "net", "gross", "returns", *([demand] if demand else []), *checks]
    elif financial or (item and metric in ("net", "gross")):
        checks = [*(m for m in ("sales", "net", "gross", "returns", "cost") if m in available), *checks]
    if loss:
        checks.extend(["sales", "cost"])
    checks = [m for m in checks if m != metric and not (m in DEMAND and metric in DEMAND)]
    if task == "overview":
        checks.extend(m for m in ("sales", "profit", "units", "margin_pct") if m in available and m != metric)
    plan = dict(task="trend" if by in TIME else "compare", metric=metric, by=by, order=order,
                drivers=proposal["drivers"] or why or task == "overview",
                decision=proposal["decision"] or action or bool(previous and prior["context"].get("decision")
                                                                  and (changed or known or why)),
                checks=list(dict.fromkeys(checks))[:6])
    if loss or len(goals) > 1:
        # A diagnostic predicate is not an instruction to promote the leader.
        plan.update(decision=False, drivers=False)
    scope = describe(rules)
    report = execute(result, text, plan, scope_checked=bool(prior or changed or rules), scope=scope,
                     full_evidence=True)
    prep = result.get("preparation") or {}
    if prep.get("excluded"):
        q = prep["quality"]
        count = str(q["total"] - sum(q[k] for k in prep["excluded"])) + "/" + str(q["total"])
        kept = [f"Retained {count} rows", f"导入保留 {count} 行"]
        scope = [f"{a} · {b}" for a, b in zip(kept, scope)] if scope else kept
    report["focus"] = dict(by=by, metric=metric, order=order, followup=bool(previous), scope=scope)
    report["context"] = dict(topic="comparison", filters=rules, decision=plan["decision"])
    if local:
        report["focus"]["local"] = True
    frame.remember(report)
    if item:
        if (report["context"].get("amount_basis") in capabilities.get("month", ())
                and not report["context"].get("restricted")):
            report["focus"]["can_consult"] = True
        if financial:
            report["context"]["financial"] = True
        if price or season or loss or len(goals) > 1:
            report["context"]["inquiry"] = dict(goals=goals, price=price, season=season, loss=loss)
            if independent:
                report["context"]["inquiry"]["independent"] = True
        inquiry.investigate(report, result, goals, price=price, season=season, loss=loss,
                            proactive=plan["decision"] or task == "overview",
                            stress=risk or bool(previous and why and not known))
        investigate_choices(report, result, goals, enabled=(
            (plan["decision"] or plan["drivers"] or task == "overview" or len(goals) > 1)
            and text == inquiry.positive_goals(text)))
        if previous and previous["by"] == "item":
            rank_transition(report, prior, previous)
        if rules.get("item", [])[:1] == ["exclude"]:
            report["focus"]["can_undo"] = True
        if (not loss and len(goals) < 2 and metric in ("net", "units")
                and {"net", "units"} <= {p["metric"] for p in report["panels"] if p["by"] == "item"}):
            ranking = ordered(report["panels"][0], order == "low")
            if len(ranking) > 2 and len(winners(ranking)) == len(winners(ranking[1:])) == 1:
                report["focus"]["can_pair"] = True
    views = proposal.get("views", ())
    if not views and previous and by == previous["by"] and metric == previous["metric"] and changed:
        views = prior["context"].get("views", ())
    corroborate(report, result, views)
    return bound_report(report, orders={**goals, metric: order})


# Local Studio supports a narrow decision family. Other questions retain the
# existing specialist dispatcher, including numbered briefs and projections.
_SPECIALIST = re.compile(r"预测|趋势|订单量|运费|交付|配送|库存|同比|环比|复购|客户|"
                         r"\b(?:forecast\w*|predict\w*|projection\w*|delivery|shipping|inventory|orders|"
                         r"customers?|trend\w*|monthly|quarterly|yearly|year.over.year)\b", re.I)
_OVERVIEW = re.compile(r"经营诊断|风险和机会|风险与机会|哪些问题值得关注|有什么值得关注|"
                       r"哪些.{0,6}(?:风险|隐患)|有什么异常|最值得关注|这份数据(?:能)?告诉(?:我|我们)什么|"
                       r"\b(?:business health|risks and opportunities|what should (?:I|we) focus on|"
                       r"what stands out|any red flags|what risks)\b", re.I)
_IMPLICIT_ITEM = re.compile(r"哪一款|畅销|热销|热卖|哪款|主打|旗舰|\b(?:best[- ]?sellers?|flagship)\b", re.I)
_UNSUPPORTED_DECISION = re.compile(r"排名前|前[两几\d]+|至少\d|不低于|不少于|多于|以上|以下|"
                                   r"流失|毛利润|净利润|净利率|利润增速|增幅|增长率|相关系数|弹性|显著性|"
                                   r"\b(?:net profit|gross profit|churn|elasticity|correlation coefficient|"
                                   r"significance|growth|top \d+|at least \d+)\b", re.I)


def local_review(result, text, prior, rescope):
    """Explicit one-way handoff from a server-verified product comparison.

    Keep the original signed turn intact. Only the local comparison path may
    inherit these filters. No provider, specialist dispatcher or plan replay.
    """
    focus = prior_plan(prior)
    check(focus.get("by") == "item" and not focus.get("pulse") and prior.get("focus")
          and isinstance(prior.get("context"), dict), "live_context")
    branch = dict(prior, focus=dict(focus, local=True))
    branch.pop("planning")
    report = local_report(result, text.strip(), branch, rescope)
    check(report and report["focus"].get("local") and "planning" not in report
          and not report["focus"].get("pulse") and report["focus"].get("by") == "item", "live_context")
    return report


_BASIS = re.compile(
    r"(?:按(?:照)?|根据|结合|用|考虑|计入|扣(?:掉|除))"
    r"(?:(?:表中|现有|已有|已知|原表|这份|实际|提供|数据中|记录|对应|它|该款|的)\s*)*成本"
    r"(?=(?:[，。,.?？!！\s]|$|(?:来|后|再|帮我|替我|给我|重新|一下|也|再帮我)*"
    r"(?:算|核算|计算|估算|核对|复算|检查)))")


def _multiple_requests(text):
    """Keep multi-goal briefs with the dispatcher. A preamble alone is no goal."""
    if re.search(r"[\n;；]|^\s*\d+[.、)]", text):
        return True
    parts = re.split(r"(?<!\d)\.\s+|。(?!\s*$)", text)
    if len(parts) < 2:
        return False
    # A single terminal ranking may carry declarative background. Pass the
    # whole input through binding, including any geographic or time scope.
    return not (len(parts) == 2 and inquiry.extrema(parts[1])
                and not (criteria(parts[0]) or action_or_rank(parts[0])
                         or re.search(r"[?？]|(?:多少|如何|什么)|\b(?:how|which|what|when|who)\b", parts[0], re.I)))


def local_report(result, text, prior=None, rescope=None):
    """No provider call. Signed prior turns and source rechecks are owned by routes."""
    product = re.search(DIMS["item"], text, re.I) or _IMPLICIT_ITEM.search(text)
    overview = _OVERVIEW.search(text)
    probe = any(p.search(text) for p in (inquiry.PRICE, inquiry.SEASON, inquiry.LOSS))
    demand = inquiry.DEMAND_WORD.search(text)
    intent = probe or demand or action_or_rank(text)
    from . import business_pulse
    available = catalog(result).get("item", ())
    # Only a non-temporal question supports this review of signed transactions.
    # A request for change must still meet the separate paired-period contract.
    review_transactions = (overview and {"net", "gross", "returns"} <= set(available)
                           and not (prior or {}).get("focus", {}).get("pulse")
                           and not any(p.search(text) for p in (business_pulse.UP, business_pulse.DOWN,
                                                               business_pulse.RECENT, business_pulse.CURRENT)))
    if (not review_transactions and business_pulse.request(text, prior) and not _SPECIALIST.search(text)
            and not any(re.search(p, text, re.I) for k, p in DIMS.items() if k != "item")
            and "item" in catalog(result)):
        return business_pulse.review(result, text, prior, rescope)
    if prior is None:
        if (len(text) > 240 or _SPECIALIST.search(text)
                or _multiple_requests(text)
                or "item" not in catalog(result)):
            return None
        if not (overview or (product and (intent or criteria(text))) or (probe and demand)):
            # Named product, no dimension keyword. Preserve specialist routing
            # unless the request can actually be bound to a unique product.
            if not criteria(text):
                return None
            try:
                named, _, _ = bind(result, text, None)
            except Stop:
                return None
            if "item" not in named:
                return None
    from .model_access import guard_question
    guard_question(text)
    check(len(text) <= 240 and not _SPECIALIST.search(text), "live_ambiguous")
    if not prior:
        standalone(text)
    scoped, rules, changed, remaining = prepare(result, text, prior, rescope, local=True)
    check(not _UNSUPPORTED_DECISION.search(remaining), "live_metric")
    check(not any(re.search(pattern, remaining, re.I) for key, pattern in DIMS.items()
                  if key != "item"), "live_ambiguous")
    known = criteria(remaining)
    demand = inquiry.DEMAND_WORD.search(remaining)
    if is_guidance(prior):
        # A change of tools needs a concrete target, not the method winner.
        check(known or demand or overview or inquiry.extrema(remaining), "live_context")
    # An accounting qualifier modifies a profit request. A cost ranking
    # or a specified cost category remains a separate measure.
    roles = remaining
    if known == ["profit"] and not re.search(r"忽略|别|不(?:按|用|算|含|考虑|计)|无需|去掉|剔除", remaining):
        roles = re.sub(_BASIS, "", remaining)
    if re.search(r"客单价|单价|价格|成本|\b(?:price|cost|average order value)\b", roles, re.I) and not probe:
        check(any(k in known for k in ("real_price", "list_price", "unit_cost", "cost")), "live_metric")
    if not (known or probe or demand or overview or changed or action_or_rank(remaining) or WHY.search(remaining)
            or (prior and RISK.search(remaining))):
        raise Stop("live_ambiguous")
    if not (known or probe or demand or overview or ACTION.search(remaining) or prior):
        raise Stop("live_metric")
    metric = (known[0] if known else "net" if review_transactions and not (prior or demand or probe)
              else "units" if not prior or probe or demand else "none")
    plan = dict(task="refine" if prior and not is_guidance(prior) else "compare", by="item", metric=metric, order="high",
                drivers=bool(overview or WHY.search(remaining)), decision=bool(overview), checks=[])
    return reconcile(scoped, text, plan, prior, rules, changed, remaining, local=True)


def action_or_rank(text):
    return (ACTION.search(text) or LOW.search(text) or HIGH.search(text)
            or re.search(r"更赚钱|最赚钱|\bmost profitable\b", text, re.I))
