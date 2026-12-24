"""Constrain Studio plans to complete, already checked aggregates. No provider prose."""

from decimal import Decimal
import re

from .reader import check
from .region_scope import SIGNAL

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
    for p in result["panels"]:
        if p["by"] not in DIMENSIONS[:6]:
            continue
        for row in p["rows"]:
            label = row[0]
            if len(label) > 1 and label.isascii():
                found = re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", text, re.I)
            elif len(label) > 1:
                found = label in text
            else:
                found = re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", text)
            check(not found, "live_scope")


def usable(p):
    return (p and len(p["rows"]) == p["groups"] and p["groups"] >= 2
            and all(r[0] != "∅" and r[1] is not None for r in p["rows"]))


def ordered(panel, low=False):
    return sorted(panel["rows"], key=lambda row: Decimal(row[1]), reverse=not low)


def winners(rows):
    return [r[0] for r in rows if Decimal(r[1]) == Decimal(rows[0][1])]


def amount(metric, value, currency):
    if metric.endswith("_pct"):
        return value + "%"
    if metric in {"sales", "profit", "net", "gross", "returns", "real_price", "list_price",
                  "unit_cost", "cost", "delivery", "storage", "inbound", "unit_inbound"} and currency != "¤":
        return f"{value} {currency}"
    return value


def execute(result, text, plan):
    check_scope(result, text)
    metric, by = plan["metric"], plan["by"]
    panels = {p["metric"]: p for p in result["panels"] if p["by"] == by and p["metric"] in METRICS}
    panel = panels.get(metric)
    check(usable(panel), "live_fields")
    keys = {r[0] for r in panel["rows"]}
    low = plan["order"] == "low"
    en, zh = METRICS[metric]
    notes = []
    want = [metric, *plan["checks"]]
    if plan["drivers"]:
        want.extend([*DRIVERS, "real_price", "units", "sales", "unit_cost"])
    if plan["decision"]:
        want.extend(["profit", "units" if "units" in panels else "observed_units", "sales"])
    selected = {m: panels[m] for m in want if m in panels and usable(panels[m])
                and {r[0] for r in panels[m]["rows"]} == keys}
    currency = result["currency"]
    if plan["task"] == "trend":
        first, last = panel["rows"][0], panel["rows"][-1]
        start, end = [amount(metric, r[1], currency) for r in (first, last)]
        notes.append([f"Observed {en} went from {start} ({first[0]}) to {end} ({last[0]}).",
                      f"{zh}从 {first[0]} 的 {start} 变为 {last[0]} 的 {end}。"])
        if plan["drivers"] or plan["decision"]:
            notes.append(["These period totals alone cannot establish a cause or select an investment.",
                          "单凭各期汇总无法确定原因或投资方向。"])
    else:
        ranking = ordered(panel, low)
        leaders = winners(ranking)
        names = ", ".join(leaders)
        best = amount(metric, ranking[0][1], currency)
        tie = len(leaders) > 1
        notes.append([f"{'Lowest' if low else 'Highest'} {en} · {names} ({best}{' each, tied' if tie else ''}).",
                      f"按{zh}衡量，{names} {'并列' if tie else ''}{'最低' if low else '最高'}，为 {best}。"])
        if metric in DEMAND:
            notes.append(["Units measure observed demand. They do not establish how many buyers prefer an item.",
                          "这里用销量衡量已观察到的需求。仅凭销量无法判断有多少人偏爱该商品。"])
        if plan["drivers"] and not tie:
            leader, second = ranking[0][0], ranking[1][0]
            contrasts = []
            for m, other in selected.items():
                if m == metric or m in DEMAND and metric in DEMAND:
                    continue
                if m in DRIVERS and result["issues"].get("volume_gap"):
                    continue
                data = {r[0]: r[1] for r in other["rows"]}
                if Decimal(data[leader]) == Decimal(data[second]):
                    continue
                a, b = (amount(m, data[k], currency) for k in (leader, second))
                contrasts.append((m, a, b))
            contrasts.sort(key=lambda c: c[0] not in DRIVERS)
            for m, a, b in contrasts[:2]:
                notes.append([f"Comparing {METRICS[m][0]}, {leader} recorded {a} against {b} for {second}.",
                              f"对比{METRICS[m][1]}，{leader} 为 {a}，第二名 {second} 为 {b}。"])
            if contrasts:
                notes.append(["These are associations. Check period coverage and promotion exposure before attributing a cause.",
                              "这些差异只能说明关联。判断原因前，还需核对各组覆盖的时期和促销曝光。"])
            else:
                notes.append(["No verified contrasting measure explains the gap. Check exposure and conversion data.",
                              "现有可比指标无法解释差距，请补充曝光和转化数据。"])
        if tie and (plan["drivers"] or plan["decision"]):
            notes.append(["There is no unique leader. Use a second criterion before choosing one.",
                          "出现并列，需先确定另一项筛选标准才能选出一个候选。"])
        if plan["decision"] and not tie:
            choice = leaders[0]
            cross = ("profit" if metric in DEMAND else "units" if "units" in selected else "observed_units")
            if metric not in (*DEMAND, "profit") or low or Decimal(ranking[0][1]) <= 0:
                notes.append(["This ranking alone is insufficient for an investment decision. Confirm the business goal and costs.",
                              "单项排名不足以支持投入决策。请先核对业务目标和成本。"])
            elif cross in selected:
                alternate = ordered(selected[cross])
                other = ", ".join(winners(alternate))
                value = amount(cross, alternate[0][1], currency)
                label, cn = METRICS[cross]
                if Decimal(alternate[0][1]) <= 0:
                    notes.append([f"No positive {label} was verified. Defer expansion and review costs and demand.",
                                  f"未核实到正的{cn}，建议暂缓扩张并复核成本与需求。"])
                else:
                    notes.append([f"For {en}, test {choice} first. For {label}, the highest value is {value} for {other}. "
                                  "Run a small pilot and check repeat demand and unit economics before committing. Future results remain uncertain.",
                                  f"如果优先考虑{zh}，建议先小规模测试 {choice}。如果优先考虑{cn}，领先的是 {other}（{value}）。"
                                  "正式投入前请验证复购和单件盈利能力，未来表现仍有不确定性。"])
            else:
                notes.append([f"Shortlist {choice} on {en} alone. Verify {METRICS[cross][0]} before committing.",
                              f"仅按{zh}可将 {choice} 列入候选。投入前还需核实{METRICS[cross][1]}。"])
    if set(plan["checks"]) - set(selected):
        notes.append(["Some requested comparisons lack complete, matching groups and were withheld.",
                      "部分对比指标缺少完整且一致的分组，已保留为证据缺口。"])
    return dict(topic="comparison", context={"topic": "comparison"}, insights=notes,
                panels=list(selected.values()),
                **{k: result[k] for k in ("currency", "sources", "rows", "links", "issues")})
