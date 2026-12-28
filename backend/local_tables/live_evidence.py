"""Constrain Studio plans to complete, already checked aggregates. No provider prose."""

from decimal import Decimal, localcontext
import re

from .reader import check
from .region_scope import SIGNAL
from .ranking import COST_METRICS, bound_report, candidate_panels, check_basis, cost_blocker, limits_for

# Never derive the outbound vocabulary from uploaded names, labels or cell values.
METRICS = {
    "units": ("units sold", "销量"), "observed_units": ("reported units", "原表销量"),
    "sales": ("sales", "销售额"), "profit": ("estimated profit", "推算利润"),
    "net": ("net amount", "净额"), "gross": ("positive sales", "正向销售额"),
    "margin_pct": ("estimated margin", "推算利润率"),
    "returns": ("reversals", "冲销额"), "return_pct": ("reversal rate", "冲销率"),
    "discount_pct": ("effective discount", "实际折扣率"),
    "real_price": ("weighted selling price", "加权成交价"),
    "list_price": ("weighted list price", "加权标价"),
    "unit_cost": ("cost per unit", "单位成本"), "cost": ("total cost", "总成本"),
    "driver_audience": ("mean audience per row", "行均受众人数"),
    "driver_frequency": ("mean frequency per row", "行均频次"),
    "driver_conversion": ("mean conversion fraction", "行均转化比例"),
    "driver_basket": ("mean units per order field", "行均每单件数"),
    "people": ("distinct customers", "去重客户数"), "score": ("average rating", "平均评分"),
    "active": ("buying customers", "购买客户数"), "new": ("first observed", "首次出现人数"),
    "repeat": ("seen earlier", "此前已出现人数"), "delay": ("mean delay in days", "平均延误天数"),
    "on_time_pct": ("on-time rate", "准时率"), "duration": ("delivery time in days", "配送天数"),
    "delivery": ("delivery cost", "配送成本"), "storage": ("storage cost", "仓储成本"),
    "inbound": ("landed cost", "到岸成本"), "unit_inbound": ("cost per unit", "单件运输成本"),
}
DIMENSIONS = ("item", "category", "group", "segment", "mode", "carrier", "month", "quarter", "year")
DEMAND = ("units", "observed_units")
DRIVERS = ("driver_audience", "driver_conversion", "driver_frequency", "driver_basket")
RESTRICT = re.compile(
    r"(?<!\d)(?:19|20)\d\d(?!\d)|\b(?:only|except|exclude|excluding|without|within|filter|"
    r"since|before|after|between|during|q[1-4]|top\s*\d+)\b|"
    r"\b(?:last|this|previous|past|next|recent)\s+(?:\d+\s+)?(?:day|week|month|quarter|year|period)s?\b|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b|"
    r"仅限|只看|仅看|排除|最近|去年|今年|上月|上个|本月|本季|上季|近\d+|第[一二三四1-4]季|[0-9]+月", re.I)


def catalog(result):
    available = {}
    for p in result["panels"]:
        if p["by"] in DIMENSIONS and p["metric"] in METRICS:
            available.setdefault(p["by"], set()).add(p["metric"])
    return {dim: sorted(available[dim]) for dim in sorted(available)}


def check_scope(result, text):
    # The ranking tool cannot filter. Reject explicit subset requests even if
    # the provider proposes an all-data calculation. Other tools own filters.
    check(not (RESTRICT.search(text) or SIGNAL.search(text.casefold())), "live_scope")
    seen = set()
    folded = text.casefold()
    simple_case = not re.search("[İı]", text)
    for p in candidate_panels(result):
        if p["by"] not in DIMENSIONS[:6]:
            continue
        for row in p["rows"]:
            label = row[0]
            if label in seen:
                continue
            seen.add(label)
            if len(label) > 1 and label.isascii():
                if simple_case and label.casefold() not in folded:
                    continue
                found = re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", text, re.I)
            elif len(label) > 1:
                found = label in text
            else:
                found = re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", text)
            check(not found, "live_scope")


def usable(p):
    return (p and len(p["rows"]) == p["groups"] and p["groups"] >= 1
            and len({r[0] for r in p["rows"]}) == p["groups"]
            and all(r[0] != "∅" and r[1] is not None for r in p["rows"]))


def ordered(panel, low=False):
    return sorted(panel["rows"], key=lambda row: Decimal(row[1]), reverse=not low)


def winners(rows):
    return [r[0] for r in rows if Decimal(r[1]) == Decimal(rows[0][1])]


def rank_transition(report, prior, previous):
    """Contrast signed ranking outcomes only. Different measures cannot be subtracted."""
    current = report["focus"]
    scoped = report["context"]["filters"] != prior["context"].get("filters", {})
    if previous.get("pulse") or (not scoped and all(previous[k] == current[k] for k in ("metric", "order"))):
        return
    labels, choices = [], []
    for turn, plan in ((prior, previous), (report, current)):
        inquiry = turn["context"].get("inquiry", {})
        panel = turn["panels"][0]
        if (inquiry.get("loss") or len(inquiry.get("goals", {})) > 1 or panel["groups"] < 2
                or plan["metric"] not in METRICS):
            return
        low = plan["order"] == "low"
        en, zh = METRICS[plan["metric"]]
        labels.append((("lowest " if low else "highest ") + en, zh + ("最低" if low else "最高")))
        # Older turns may be bounded previews. Require exact ordering and tie
        # metadata for any preview instead of inferring a unique winner.
        window = panel.get("ranking", {})
        if len(panel["rows"]) < panel["groups"] and (
                window.get("order") != plan["order"] or window.get("ties") != 1):
            return
        names = winners(ordered(panel, low))
        if len(names) != 1:
            return
        choices.append(names[0])
    before, after = choices
    old, new = labels
    en = f"remains {before}" if before == after else f"changes from {before} to {after}"
    zh = f"仍为 {before}" if before == after else f"由 {before} 变为 {after}"
    caveat = (" The filter changed. This is not a time trend.", "筛选范围已变，不能据此判断走势。") if scoped else ("", "")
    report["insights"].insert(1, [
        f"Previous ranking by {old[0]}, now by {new[0]}. The first product {en}.{caveat[0]}",
        f"上轮按{old[1]}，本轮按{new[1]}，首位商品{zh}。{caveat[1]}"])


def _names(labels):
    """Count all tied names before reducing the displayed list."""
    return ", ".join(labels[:3]) + (f" (+{len(labels)-3})" if len(labels) > 3 else "")


def amount(metric, value, currency):
    if metric.endswith("_pct"):
        return value + "%"
    if metric in {"sales", "profit", "net", "gross", "returns", "real_price", "list_price",
                  "unit_cost", "cost", "delivery", "storage", "inbound", "unit_inbound"} and currency != "¤":
        return f"{value} {currency}"
    return value


def _gap(metric, a, b, currency):
    """Magnitude for reading. Use percentage points for rates and avoid a zero/negative base."""
    with localcontext() as ctx:
        ctx.prec = max(34, len(a) + len(b) + 4)
        target, base = Decimal(a), Decimal(b)
        delta = abs(target - base)
        text = format(delta, "f")
        if delta and len(text.partition(".")[2]) > 4:
            digits = max(2, 1 - delta.adjusted())
            short = f"{delta:.{digits}f}".rstrip("0").rstrip(".")
            text = ("≈" if Decimal(short) != delta else "") + short
        if metric.endswith("_pct"):
            return text + " percentage points", text + " 个百分点"
        value = amount(metric, text, currency)
        if metric in (*DEMAND, "sales", "profit", "gross", "net") and target >= 0 and base > 0:
            rate = delta * 100 / base
            if Decimal(".01") <= rate < 10000:
                value += f" ({rate:.2f}%)"
        return value, value


def _trend(panel, plan, currency):
    rows = panel["rows"]  # ordered by calendar in Cube.rows
    first, last = rows[0], rows[-1]
    metric = plan["metric"]
    en, zh = METRICS[metric]
    start, end = [amount(metric, r[1], currency) for r in (first, last)]
    change = Decimal(last[1]).compare(Decimal(first[1]))
    gap, diff = _gap(metric, last[1], first[1], currency)
    direction = "rose by " if change > 0 else "fell by "
    direction_zh = "增加 " if change > 0 else "减少 "
    summary = direction + gap if change else "was unchanged"
    summary_zh = direction_zh + diff if change else "持平"
    notes = [[f"Observed {en} went from {start} ({first[0]}) to {end} ({last[0]}). It {summary}.",
              f"{zh}从 {first[0]} 的 {start} 变为 {last[0]} 的 {end}，首尾{summary_zh}。"]]
    if len(rows) >= 3:
        rises = sum(Decimal(a[1]) < Decimal(b[1]) for a, b in zip(rows, rows[1:]))
        falls = sum(Decimal(a[1]) > Decimal(b[1]) for a, b in zip(rows, rows[1:]))
        notes.append([f"Comparing successive observations across {len(rows)} periods, {rises} rose and {falls} fell.",
                      f"逐次比较 {len(rows)} 个有记录的时期，{rises} 次上升、{falls} 次下降。"])
    if plan["drivers"] or plan["decision"]:
        notes.append(["Check period coverage and seasonal effects before interpreting the change. Causes and future returns remain uncertain.",
                      "请先核对首尾期间是否完整，并对照往年同期。仅凭这些观测无法确定原因或未来回报。"])
    return notes


def _values(panel):
    return {row[0]: row[1] for row in panel["rows"]}


def _profit_bridge(selected, first, second, currency):
    """Explain a profit difference by accounting identity only when both groups reconcile."""
    if not {"profit", "cost", "sales"} <= selected.keys():
        return None
    differences = []
    for name in (first, second):
        points = [next(row for row in selected[m]["rows"] if row[0] == name)
                  for m in ("profit", "sales", "cost")]
        profit, sales, cost = [Decimal(row[1]) for row in points]
        if len({r[2] for r in points}) != 1 or profit != sales - cost:
            return None
        differences.append((sales, cost))
    sale, cost = [amount("sales", format(a - b, "+f"), currency)
                  for a, b in zip(*differences)]
    return [f"Comparing {first} with {second}, sales changed by {sale} and costs by {cost}. "
            "The profit gap equals the sales gap less the cost gap.",
            f"对比 {first} 与 {second}，销售额差为 {sale}，成本差为 {cost}。两项相减即为推算利润差。"]


def _contrasts(selected, metric, first, second, currency, issues):
    """Align labels, not sort positions. Never use unreconciled modeled drivers to explain quantity."""
    contrasts = []
    for name, panel in selected.items():
        if name == metric or (metric in DEMAND and name in DEMAND):
            continue
        if name in DRIVERS and issues.get("volume_gap"):
            continue
        data = _values(panel)
        if Decimal(data[first]) == Decimal(data[second]):
            continue
        a, b = (amount(name, data[k], currency) for k in (first, second))
        contrasts.append((name, a, b))
    priority = {
        "profit": ("margin_pct", "units", "sales", "unit_cost"),
        "margin_pct": ("unit_cost", "real_price", "profit"),
        "sales": ("units", "real_price"),
    }.get(metric, (*DRIVERS, "profit", "real_price"))
    contrasts.sort(key=lambda c: priority.index(c[0]) if c[0] in priority else len(priority))
    notes = [[f"Comparing {METRICS[m][0]}, {first} recorded {a} and {second} recorded {b}.",
              f"对比{METRICS[m][1]}，{first} 为 {a}，{second} 为 {b}。"]
             for m, a, b in contrasts[:2]]
    if metric == "profit":
        bridge = _profit_bridge(selected, first, second, currency)
        if bridge:
            notes = [bridge, *notes[:1]]
    if notes:
        notes.append(["These are associations. Check coverage and exposure over the same period before attributing a cause.",
                      "这些差异只能说明关联。判断原因前，请核对各组同期覆盖范围及曝光机会。"])
    else:
        notes.append(["No verified contrast explains the gap. Compare groups over matched periods with consistent coverage.",
                      "没有可靠的对比项能解释差距，请补充同期、覆盖范围一致的数据。"])
    return notes


# True selects the lower observed figure. Total spend is not a unit cost.
_SERVICE = {"unit_inbound": True, "delay": True, "duration": True, "on_time_pct": False}


def _service_check(selected, metric, choice, currency, issues):
    en, zh = METRICS[metric]
    if issues.get("unit_cost_gap") or issues.get("orphan") or issues.get("mismatch"):
        return ["This ranking alone cannot justify a switch. Reconcile shipment records and unit costs first.",
                "请先核对运输记录与单件成本，暂缓切换方案。"]
    for name, low in _SERVICE.items():
        if name == metric or name not in selected:
            continue
        rows = ordered(selected[name], low)
        winners_list = winners(rows)
        label, cn = METRICS[name]
        current = amount(name, _values(selected[name])[choice], currency)
        top = amount(name, rows[0][1], currency)
        if choice not in winners_list:
            other = _names(winners_list)
            return [f"For {en}, {choice} leads. On {label}, {choice} recorded {current} against {top} for {other}. "
                    "Check the same routes and shipment sizes before switching.",
                    f"按{zh}看，{choice} 领先。对比{cn}，{choice} 为 {current}，{other} 为 {top}。"
                    "请先按相同线路和运量复核两种方案。"]
    return [f"For {en}, shortlist {choice}. Verify unit cost, service targets and route coverage before switching.",
            f"可按{zh}将 {choice} 列为候选，切换前请核对单件成本、时效要求和线路覆盖。"]


def _decision(selected, metric, ranking, low, currency, issues):
    choice = ranking[0][0]
    en, zh = METRICS[metric]
    if selected[metric]["by"] in ("carrier", "mode") and _SERVICE.get(metric) == low:
        return _service_check(selected, metric, choice, currency, issues)
    if metric in ("net", "gross") and not low and "profit" not in selected:
        return [f"Check costs and reversals for {choice} before expanding. Transaction amounts alone cannot verify profit.",
                f"请先核对 {choice} 的成本和冲销记录。仅凭交易金额无法判断盈利，暂缓扩大投入。"]
    if metric not in (*DEMAND, "profit", "margin_pct", "sales") or low:
        return ["This ranking alone cannot determine investment priority. Confirm the target and acceptable cost.",
                "单项排名不足以确定投入优先级。请确认目标和可接受的成本。"]
    if Decimal(ranking[0][1]) <= 0:
        return [f"No positive {en} was verified. Defer expansion and review costs and demand.",
                f"未核实到正的{zh}，建议暂缓扩张并复核成本与需求。"]
    cross = ("units" if "units" in selected else "observed_units") if metric == "profit" else "profit"
    label, cn = METRICS[cross]
    if cross not in selected:
        return [f"This ranking alone puts {choice} first on {en}. Verify {label} across the same groups before investing.",
                f"{choice} 的{zh}领先。请先补充同一组候选的{cn}，再决定是否投入。"]
    alternate = ordered(selected[cross])
    top = winners(alternate)
    value = amount(cross, alternate[0][1], currency)
    other = _names(top)
    current = _values(selected[cross])[choice]
    if Decimal(alternate[0][1]) <= 0:
        return [f"No positive {label} was verified. Defer expansion and review costs and demand.",
                f"未核实到正的{cn}，建议暂缓扩张并复核成本与需求。"]
    if Decimal(current) <= 0:
        own = amount(cross, current, currency)
        return [f"For {choice}, {label} is {own}. Defer expansion. Check {other} ({value}) against the original goal first.",
                f"{choice} 的{cn}为 {own}，建议暂缓扩张。可先核对{cn}领先的 {other}（{value}）是否满足原目标。"]
    if issues.get("volume_gap") or issues.get("price_gap") or issues.get("cost_gap"):
        return [f"For {en}, {choice} leads. The highest {label} is {value} for {other}. Reconcile the flagged inputs before a pilot.",
                f"按{zh}看，{choice} 领先。按{cn}看，{other} 最高（{value}）。请先核对数据检查中标出的差异，再考虑试点。"]
    if metric in (*DEMAND, "sales", "profit") and len({r[2] for r in ranking}) > 1:
        return [f"For {en}, {choice} leads. The highest {label} is {value} for {other}. "
                "Record counts vary. Compare matched periods and selling days before a pilot.",
                f"{choice} 的{zh}领先，{other} 的{cn}最高（{value}）。各组记录数不同，请先按同期、相同在售天数复核。"]
    if len(top) > 1:
        return [f"For {en}, {choice} leads. {other} tie on {label} ({value}). Compare repeat demand before choosing.",
                f"{choice} 的{zh}领先。{other} 的{cn}并列最高（{value}），请再比较复购表现后选择。"]
    if choice == other:
        return [f"For both {en} and {label}, {choice} leads. Run a small pilot and track repeat purchases and profit per unit.",
                f"{choice} 的{zh}与{cn}均领先。建议先小规模试点，跟踪复购和单件盈利。"]
    return [f"For {en}, test {choice} first. The highest {label} is {value} for {other}. "
            "Compare repeat sales and profit per unit under equal exposure before committing.",
            f"优先{zh}可先试点 {choice}。按{cn}看，{other} 领先（{value}）。"
            "正式投入前，建议在同等曝光下对比两者的复购与单件盈利。"]


def execute(result, text, plan, *, scope_checked=False, scope=None, full_evidence=False):
    check_basis(result, text)
    if scope_checked is not True:
        check_scope(result, text)
    metric, by = plan["metric"], plan["by"]
    panels = {p["metric"]: p for p in candidate_panels(result) if p["by"] == by and p["metric"] in METRICS}
    if issue := cost_blocker(result):
        for key in COST_METRICS:
            panels.pop(key, None)
        check(metric not in COST_METRICS, issue)
    panel = panels.get(metric)
    if panel and by == "item" and panel["groups"] > 40:
        check(panel["groups"] == len(panel["rows"]), "live_groups")
    check(usable(panel), "live_fields")
    keys = {r[0] for r in panel["rows"]}
    low = plan["order"] == "low"
    en, zh = METRICS[metric]
    notes = []
    want = [metric, *plan["checks"]]
    if plan["drivers"]:
        want.extend([*DRIVERS, "real_price", "units", "sales", "unit_cost"])
        if metric in ("profit", "margin_pct"):
            want.extend(["margin_pct", "profit", "cost"])
    if (plan["drivers"] or plan["decision"]) and by in ("carrier", "mode"):
        want.extend(_SERVICE)
    if plan["decision"]:
        want.extend(["profit", "units" if "units" in panels else "observed_units", "sales", "margin_pct"])
    selected = {m: panels[m] for m in want if m in panels and usable(panels[m])
                and {r[0] for r in panels[m]["rows"]} == keys}
    currency, issues = result["currency"], result["issues"]
    limits = limits_for(result, by, scope)
    if len(keys) == 1:
        name, value = panel["rows"][0][:2]
        figure = amount(metric, value, currency)
        notes.append([f"{name} recorded {figure} for {en}. Only one observation group. No ranking or trend is possible.",
                      f"{name} 的{zh}为 {figure}。仅一组观测，无法排名或判断趋势。"])
    elif plan["task"] == "trend":
        notes = _trend(panel, plan, currency)
    else:
        ranking = ordered(panel, low)
        leaders = winners(ranking)
        names = _names(leaders)
        best = amount(metric, ranking[0][1], currency)
        tie = len(leaders) > 1
        lead = [f"{'Lowest' if low else 'Highest'} {en} · {names} ({best}{' each, tied' if tie else ''}).",
                f"按{zh}衡量，{names} {'并列' if tie else ''}{'最低' if low else '最高'}，为 {best}。"]
        if not tie:
            seconds = winners(ranking[1:])
            next_best = _names(seconds)
            gap, diff = _gap(metric, ranking[0][1], ranking[1][1], currency)
            lead[0] += f" {gap} {'below' if low else 'above'} {next_best}."
            lead[1] += f"比 {next_best} {'低' if low else '高'} {diff}。"
        notes.append(lead)
        if metric in DEMAND:
            if metric == "units" and "gross" in panels and "net" in panels:
                notes.append(["Units count positive-quantity sales with positive amounts, excluding reversals and free lines.",
                              "销量按数量与金额均为正的销售行统计，不计入冲销和零金额行。"])
            notes.append(["Units measure observed demand. They do not establish how many buyers prefer an item.",
                          "这里用销量衡量已观察到的需求。仅凭销量无法判断有多少人偏爱该商品。"])
        if plan["drivers"] and not tie:
            if len(seconds) == 1:
                notes.extend(_contrasts(selected, metric, names, seconds[0], currency, issues))
            else:
                notes.append(["The next rank is tied. Choose a comparison group before assessing drivers.",
                              "下一名有并列，请先选定对比对象再分析原因。"])
        if tie and (plan["drivers"] or plan["decision"]):
            notes.append(["There is no unique leader. Use a second criterion before choosing one.",
                          "出现并列，需先确定另一项筛选标准才能选出一个候选。"])
        if plan["decision"] and not tie and not limits:
            if metric == "profit" and "margin_pct" in selected:
                margin = ordered(selected["margin_pct"])
                other = _names(winners(margin))
                compared = (plan["drivers"] and len(seconds) == 1 and other == seconds[0]
                            and any(note[0].startswith("Comparing estimated margin,") for note in notes))
                if other != names and not compared:
                    own = _values(selected["margin_pct"])[names]
                    notes.append([f"Comparing estimated margins, {names} earned {own}%. {other} led at {margin[0][1]}%.",
                                  f"对比推算利润率，{names} 为 {own}%，{other} 最高（{margin[0][1]}%）。"])
            notes.append(_decision(selected, metric, ranking, low, currency, issues))
    if set(plan["checks"]) - set(selected):
        notes.append(["Some requested comparisons lack complete, matching groups and were withheld.",
                      "部分对比指标缺少完整且一致的分组，已保留为证据缺口。"])
    if limits:
        for i in range(2):
            notes[0][i] = " ".join(pair[i] for pair in [*limits, notes[0]])
        if plan["decision"]:
            notes.append(["Defer investment until the scope and evidence above can be verified.",
                          "请先按上述范围和证据缺口复核，暂缓投入决策。"])
    report = dict(topic="comparison", context={"topic": "comparison"}, insights=notes,
                ranking_limits=limits, panels=list(selected.values()),
                **{k: result[k] for k in ("currency", "sources", "rows", "links", "issues")})
    return report if full_evidence else bound_report(report, orders={metric: plan["order"]})
