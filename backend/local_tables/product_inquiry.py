"""Evidence checks shared by product comparisons in Studio. Never call a provider."""
from decimal import Decimal
import re

from .live_evidence import DEMAND, METRICS, amount, ordered, winners
from .ranking import limits_for
from .reader import check

PRICE = re.compile(r"越便宜|越贵|价格(?:越|和|与|对|有|呢)|低价.{0,8}(?:销量|卖)|(?<!最)便宜.{0,10}(?:销量|卖)|价[格钱](?!最).{0,8}销量|"
                   r"销量.{0,8}价格(?!最)|\b(?:cheaper|lower prices?|less expensive|(?<!lowest )(?<!highest )prices? (?:and|affect|relat\w*|matter|impact|vs))\b", re.I)
SEASON = re.compile(r"季节|淡旺季|旺季|月份.{0,6}(?:有关|关系|影响)|\bseason(?:s|al|ality|ally)?\b", re.I)
LOSS = re.compile(r"亏钱|亏损|赔钱|负利润|利润为负|\b(?:loss(?:es)?|unprofitable|not profitable|lose money|los(?:ing|es) money|negative profits?)\b", re.I)
DEMAND_WORD = re.compile(r"人气|受欢迎|畅销|热销|热卖|销量|卖[的得]?(?:最好|最多)|销售量|"
                         r"\b(?:popular\w*|best[- ]?sellers?|best[- ]selling|demand|units(?: sold)?|quantity|sales volume|sell(?:s)? (?:the )?(?:best|most))\b", re.I)
# A financial objective can be screened against transaction amounts when
# profitability is unknown. Keep it distinct from merchandise returns and ROI.
FINANCIAL = r"收益(?!率)|回报(?!率)|\b(?:financial returns?|best return(?! rate)|brings? in (?:the )?most money)\b"
NET = r"净(?:交易额|销售额|成交额|营收|收入|额)|\bnet (?:sales|revenue|amount|turnover|transaction (?:amount|value))\b"
GROSS = r"正向销售额|毛销售额|销售总额|正向交易额|\b(?:gross|positive) (?:sales|revenue|transaction (?:amount|value))\b"
# Associate an extreme with the adjacent metric. A global "lowest" cannot
# change the direction of a different objective in the same sentence.
_NOUN = {
    "units": r"销量|销售量|销售数量|售出件数|\b(?:sales volume|volume|units(?: sold)?|quantity|demand)\b",
    "real_price": r"成交价|价格|\b(?:weighted selling price|selling price|price)\b",
    "profit": r"利润(?!率)|盈利|最赚钱|(?<=most )profitable|(?<=least )profitable|\bprofits?\b(?!\s+margin)",
    "margin_pct": r"利润率|毛利率|\b(?:profit )?margin\b",
    "financial": FINANCIAL,
    "net": NET,
    "gross": GROSS,
    "returns": r"冲销(?:金额|额)|\breversal amounts?\b",
    "return_pct": r"退货率|冲销率|\b(?:return|reversal) rate\b",
    "sales": r"(?<!净)(?<!正向)销售额|(?<!净)营收|(?<!net )(?<!gross )(?<!positive )\b(?:revenue|gmv|sales(?! volume))\b",
}
_EXTREME = r"最高|最大|最多|最低|最少|最小|第一名?|\b(?:highest|lowest|most|least|fewest|largest|smallest|minimum|maximum)\b"
_DOWN = re.compile(r"最低|最少|最小|lowest|least|fewest|smallest|minimum", re.I)


_NEGATED = re.compile(
    rf"(?:而不是|(?<!是)不是(?=.{{0,16}}而是)|不要(?:按|看|用|考虑)?|不看|忽略|不用|不考虑|不按|\b(?:not|instead of|rather than|ignore)(?: the)?)"
    rf"\s*(?:{_EXTREME})?\s*(?:的)?(?:{'|'.join(_NOUN.values())})\s*(?:{_EXTREME}|排名)?", re.I)


def positive_goals(text):
    revised, count = _NEGATED.subn(" ", text)
    if count:
        check(any(re.search(n, revised, re.I) for n in _NOUN.values())
              or re.search(r"赚钱|profitable", revised, re.I), "live_ambiguous")
    return revised


def extrema(text):
    goals = {}
    spans = []
    for metric, name in _NOUN.items():
        for regex in (rf"(?:{name})\s*(?:是|为|the |is the )?\s*(?P<order>{_EXTREME})",
                      rf"(?P<order>{_EXTREME})\s*(?:的|number of )?\s*(?:{name})"):
            for hit in re.finditer(regex, text, re.I):
                direction = "low" if _DOWN.fullmatch(hit["order"]) else "high"
                check(metric not in goals or goals[metric] == direction, "live_ambiguous")
                goals[metric] = direction
                spans.append((hit.start(), metric))
    # Preserve the spoken objective order, including a superlative expressed
    # as a verb rather than a separate direction and metric.
    for metric, direction, pattern in (
        ("units", "high", r"最受欢迎|最畅销|卖[的得]?最(?:多|好)|"
                          r"\b(?:most popular|sells? (?:the )?(?:best|most)|best[- ]selling|best[- ]?seller)\b"),
        ("units", "low", r"卖[的得]?最少|\bsells? (?:the )?fewest\b"),
        ("profit", "high", r"最赚钱"),
        ("real_price", "low", r"最便宜|\bcheapest\b"),
        ("real_price", "high", r"最贵|\bmost expensive\b"),
    ):
        if hit := re.search(pattern, text, re.I):
            check(goals.get(metric, direction) == direction, "live_ambiguous")
            goals[metric] = direction
            spans.append((hit.start(), metric))
    return {key: goals[key] for _, key in sorted(spans)}


def _labels(names):
    return ", ".join(names[:4]) + (f" (+{len(names)-4})" if len(names) > 4 else "")


def separate(text):
    """Distinguish 'who leads each?' from 'who meets both?'."""
    return (re.search(r"分别|各自|\b(?:respectively|separately|individually)\b", text, re.I)
            or len(re.findall(r"哪个|哪款|哪种|谁|\b(?:which|who)\b", text, re.I)) >= 2)


def individual_orders(text, known, goals):
    # Share a superlative only if the request explicitly distributes it.
    # Do not turn an incidental question about cost into a new cost ranking.
    if (len(known) > 1 and re.search(r"分别|各自|\b(?:respectively|separately|individually)\b", text, re.I)
            and not goals):
        orders = {"low" if _DOWN.fullmatch(m[0]) else "high"
                  for m in re.finditer(rf"{_EXTREME}|\bleads?\b", text, re.I)}
        if len(orders) == 1:
            return dict.fromkeys(known, next(iter(orders)))
        check(not orders, "live_ambiguous")
    return goals


def joint(report, goals):
    panels = {p["metric"]: p for p in report["panels"] if p["by"] == "item"}
    individual = report["context"].get("inquiry", {}).get("independent")
    if not individual and not goals.keys() <= panels.keys():
        return ["The combined ranking is unverified. Check costs, coverage and scope for all products.",
                "多项排名暂不能合并判断。请核对所有商品的成本、覆盖日期和范围。"]
    common = None
    en, zh = [], []
    for key, direction in goals.items():
        label, cname = METRICS[key]
        if key not in panels:
            en.append(f"Insufficient evidence for {label}. Check coverage and missing inputs")
            zh.append(f"{cname}证据不足，请核对记录覆盖范围并补齐所需字段")
            continue
        rows = ordered(panels[key], direction == "low")
        if len(rows) < 2:
            return ["At least two products are required.", "至少需要两个商品才能比较。"]
        names = winners(rows)
        common = set(names) if common is None else common.intersection(names)
        val = amount(key, rows[0][1], report["currency"])
        en.append(f"{'Lowest' if direction == 'low' else 'Highest'} {label} · {_labels(names)} ({val})")
        zh.append(f"{cname}{'最低' if direction == 'low' else '最高'}为 {_labels(names)}（{val}）")
    if report["ranking_limits"]:
        return ["The combined ranking is unverified. Within the retained scope, " + ". ".join(en) + ".",
                "多项排名暂不能合并判断。仅按当前保留的数据分别核对，" + "，".join(zh) + "。"]
    if individual:
        return ["Cross-check · Within the retained scope, " + ". ".join(en) + ".",
                "同步核对 · 仅在当前保留的范围内，" + "，".join(zh) + "。"]
    same = _labels(sorted(common))
    return [(f"Meets all criteria · {same}. " if same else "No product meets all criteria. ") + ". ".join(en) + ".",
            (f"同时满足条件的商品为 {same}。" if same else "没有商品同时满足全部条件。") + "，".join(zh) + "。"]


def loss_check(report, *, explicit, direction):
    """Screen sold items independently of the displayed top rank. No invented threshold."""
    panels = {p["metric"]: p for p in report["panels"] if p["by"] == "item"}
    volume = next((panels[k] for k in DEMAND if k in panels), None)
    if (not volume or "profit" not in panels or report["ranking_limits"]
            or any(report["issues"].get(k) for k in ("price_gap", "cost_gap", "volume_gap"))):
        return (["Loss check withheld. Verify prices, costs, quantities and comparable dates for all items.",
                 "亏损筛查证据不足。请补齐并核对所有商品的成交价、成本、销量及可比日期。"] if explicit else None)
    qty = ordered(volume, direction == "low")
    profit = {r[0]: r for r in panels["profit"]["rows"]}
    if any(r[0] not in profit or r[2] != profit[r[0]][2] for r in qty):
        return ["Profit and units cover different records. Reconcile them first.", "利润与销量覆盖的记录不一致，请先对账。"]
    if direction:
        top = set(winners(qty))
        qty = [r for r in qty if r[0] in top]
    sold = [r for r in qty if Decimal(r[1]) > 0]
    if not sold:
        return ["No positive unit totals to check.", "没有正销量商品可供筛查。"] if explicit else None
    losses = [r for r in sold if Decimal(profit[r[0]][1]) < 0]
    en, zh = "Across all products with sales, ranked by units", "按销量从高到低核查全部正销量商品"
    if direction:
        en, zh = (("Among products with the lowest sales volume", "在销量最低的商品中") if direction == "low"
                  else ("Among demand leaders", "在销量最高的商品中"))
    examples = ", ".join(f"{name} ({units} / {amount('profit', profit[name][1], report['currency'])})"
                         for name, units, *_ in (losses or sold)[:3])
    if not losses:
        if not explicit:
            return None
        line = [f"{en}, none of {len(sold)} had negative estimated profit.",
                f"{zh}，{len(sold)} 款中未发现推算利润为负的商品。"]
        if direction:
            line[0] += f" Units / estimated profit · {examples}."
            line[1] += f"销量 / 推算利润分别为 {examples}。"
        return line
    explanation = ["", ""]
    if "sales" in panels and "cost" in panels:
        name = losses[0][0]
        rows = [next(row for row in panels[k]["rows"] if row[0] == name) for k in ("sales", "cost")]
        sale, cost = rows
        if (sale[2] == cost[2] == profit[name][2]
                and Decimal(sale[1]) - Decimal(cost[1]) == Decimal(profit[name][1])):
            a, b = (amount("sales", row[1], report["currency"]) for row in rows)
            explanation = [f" For {name}, sales of {a} fell short of costs of {b}.",
                           f"{name} 的销售额 {a} 低于总成本 {b}。"]
    return [f"{en}, {len(losses)} of {len(sold)} had negative estimated profit. Units / estimated profit · "
            f"{examples}.{explanation[0]} Check unit costs and discounts before restocking.",
            f"{zh}，{len(sold)} 款中有 {len(losses)} 款推算亏损。销量 / 推算利润分别为 {examples}。{explanation[1]}补货前先核对单件成本和折扣。"]


def _financial_check(report):
    """Give the basis and a review candidate, never invent an unobserved profit."""
    panels = {p["metric"]: p for p in report["panels"] if p["by"] == "item"}
    metric = report["focus"]["metric"]
    low = report["focus"]["order"] == "low"
    if metric == "profit":
        basis = ["Ranked by estimated profit after recorded costs.", "收益按扣除已记录成本后的推算利润比较。"]
        if "sales" in panels and panels["sales"]["groups"] > 1:
            sales = ordered(panels["sales"])
            names = _labels(winners(sales))
            value = amount("sales", sales[0][1], report["currency"])
            basis[0] += f" Highest sales · {names} ({value})."
            basis[1] += f"销售额最高为 {names}（{value}）。"
        return basis
    basis = (["Net transaction amount equals positive sales less reversals.", "净交易额为正向销售额减去冲销额。"]
             if metric == "net" else ["Using recorded sales.", "按已记录的销售额筛选。"])
    rows = ordered(panels[metric], low)
    if metric == "net" and "gross" in panels and len(rows) > 1:
        sales = ordered(panels["gross"])
        names = _labels(winners(sales))
        value = amount("gross", sales[0][1], report["currency"])
        basis[0] += f" Highest positive sales · {names} ({value})."
        basis[1] += f"正向销售额最高为 {names}（{value}）。"
    if not report["context"].get("financial"):
        return basis
    if not low and len(rows) > 1 and Decimal(rows[0][1]) > 0 and len(winners(rows)) == 1:
        name = rows[0][0]
        basis[0] += f" Treat {name} as a candidate for review only."
        basis[1] += f"{name} 仅列为当前范围内的复核候选。"
    basis[0] += " Profit is unverified. Supply and check product and fulfilment costs before deciding what to keep selling."
    basis[1] += "目前无法确认利润。请补齐并核对采购和履约成本，再判断是否继续销售。"
    return basis


def investigate(report, data, goals, *, price, season, loss, proactive, stress=False):
    """Keep the primary panel intact. Expose a separate result for each requested check."""
    notes = []
    from .transaction_checks import inspect
    checks, aligned = inspect(report, stress=stress) if stress or proactive or report["context"].get("financial") else ([], True)
    if aligned and (
            report["context"].get("financial") or report["focus"]["metric"] == "net"):
        notes.append(_financial_check(report))
    notes.extend(checks)
    comparable = dict(report, ranking_limits=limits_for(data, "item"))
    if len(goals) > 1:
        notes.append(joint(comparable, goals))
    if loss or proactive:
        direction = next((goals[k] for k in DEMAND if k in goals), None) if loss else None
        risk = loss_check(comparable, explicit=loss, direction=direction)
        if risk:
            notes.append(risk)
    if price or season:
        from .demand_probe import probe
        units = next((p["metric"] for p in report["panels"] if p["metric"] in DEMAND), None)
        if units:
            evidence, extra = probe(data, units, price=price, season=season)
            notes.extend(evidence)
            keys = {(p["metric"], p["by"]) for p in report["panels"]}
            report["panels"].extend(p for p in extra if (p["metric"], p["by"]) not in keys)
        else:
            notes.append(["Price and season checks need observed units.", "缺少可核对的实际销量，无法验证价格或季节关系。"])
    if notes:
        # Keep limitations at the front when the user has narrowed the scope.
        index = 0 if (loss or len(goals) > 1) and not report["ranking_limits"] else 1
        report["insights"][index:index] = notes
        report["inquiry"] = notes
