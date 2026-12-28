"""Bounded checks against the same authorized aggregates as the demand ranking."""

from decimal import Decimal, InvalidOperation, localcontext
from itertools import groupby
import re

from .ranking import candidate_panels


def _number(value):
    if not isinstance(value, str):
        return None
    try:
        n = Decimal(value)
    except InvalidOperation:
        return None
    return n if n.is_finite() and n >= 0 else None


def _points(panel, limit=None):
    """Require unique, complete labels. A display slice is not a sample."""
    rows = panel.get("rows", []) if panel else []
    if not rows or (limit is not None and len(rows) > limit) or len(rows) != panel.get("groups"):
        return {}
    values = {}
    for row in rows:
        if len(row) < 3 or not row[0] or row[0] == "∅" or row[0] in values:
            return {}
        value = _number(row[1])
        if value is None or type(row[2]) is not int or row[2] < 1:
            return {}
        values[row[0]] = (value, row[2])
    return values


def _pair_counts(items, prices):
    """Exact pair counts in O(n log n), without materializing n(n-1)/2 pairs.

    Query the Fenwick tree before inserting a whole equal-price block so
    equal prices are counted exactly once, independent of unit ties.
    """
    ranks = {q: i for i, q in enumerate(sorted({v[0] for v in items.values()}), 1)}
    tree = [0] * (len(ranks) + 1)

    def prefix(i):
        total = 0
        while i:
            total += tree[i]
            i -= i & -i
        return total

    ordered = sorted(prices, key=lambda k: (prices[k][0], k))
    more = less = equal_units = equal_price = seen = 0
    cheapest_lower = example = None
    for _, names in groupby(ordered, key=lambda k: prices[k][0]):
        block = list(names)
        equal_price += len(block) * (len(block)-1) // 2
        for name in block:
            i = ranks[items[name][0]]
            below, through = prefix(i-1), prefix(i)
            more += seen - through
            less += below
            equal_units += through - below
            if below and example is None:
                example = cheapest_lower, name
        for name in block:
            if cheapest_lower is None or items[name][0] < items[cheapest_lower][0]:
                cheapest_lower = name
            i = ranks[items[name][0]]
            while i < len(tree):
                tree[i] += 1
                i += i & -i
        seen += len(block)
    return more, less, equal_units, equal_price, example


def _price(items, panel, issues):
    if any(not q for q, _ in items.values()):
        return ("A product has zero units. No weighted selling price can be verified for it.",
                "有商品销量为零，无法核实其加权成交价。"), None
    if len(items) < 2:
        return ("Compare at least two products with verified units.",
                "请提供至少两个商品的有效销量。"), None
    prices = _points(panel)
    if issues.get("price_gap") or prices.keys() != items.keys():
        return ("Verify weighted selling prices for every product, including discounts. List prices cannot substitute.",
                "请核对每个商品的折后加权成交价，不能用标价代替。"), None
    for row in panel["rows"]:
        qty, count = items[row[0]]
        if count != row[2] or len(row) < 5 or _number(row[4]) != qty:
            return ("Check each product's positive unit total and its selling price weight over the same records.",
                    "请核对每个商品的销量是否大于零，以及同批成交价的加权件数是否与销量一致。"), None

    # Compare the displayed weighted prices so users can reproduce ties exactly.
    more, less, equal_units, equal_price, example = _pair_counts(items, prices)
    if not more + less + equal_units:
        return ("All weighted selling prices are equal at the displayed precision. Compare different price points.",
                "按显示精度，所有商品的加权成交价均为同价，无法判断价格关系。"), panel
    total = more + less + equal_units + equal_price
    en = (f"Across {total} pairs by displayed weighted selling price, the cheaper product "
          f"had higher sales volume in {more} and lower volume in {less}. "
          f"{equal_units} tied on units and {equal_price} tied on price.")
    zh = (f"按显示的加权成交价比较 {total} 对商品。低价商品销量更高 {more} 对、更低 {less} 对、"
          f"同销量 {equal_units} 对，另有同价 {equal_price} 对。")
    if example:
        a, b = example
        en += (f" One counterexample is {a} at {prices[a][0]} with {items[a][0]} units, "
               f"below {b} at {prices[b][0]} with {items[b][0]} units.")
        zh += (f"反例是 {a}，成交价 {prices[a][0]}、销量 {items[a][0]}，"
               f"低于 {b} 的销量 {items[b][0]}（成交价 {prices[b][0]}）。")
    elif not equal_units:
        en += " The cheaper product sold more in every pair with distinct prices."
        zh += "所有价格不同的商品对中，低价商品的销量都更高。"
    return (en + " This cannot establish causation. Compare the same product before and after a price change.",
            zh + "跨商品比较无法证明因果。可再核对同一商品调价前后的曝光与销量。"), panel


def _season(items, panel):
    months = _points(panel, 240)
    gap = ("Provide monthly units for at least two consecutive full calendar years in this scope. Check missing months and totals.",
           "请提供当前范围内至少连续两个完整自然年的逐月销量，核对缺月和汇总差异。")
    if len(months) < 24 or any(not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", m) for m in months):
        return gap, None
    first, last = int(min(months)[:4]), int(max(months)[:4])
    # Every label is distinct and valid, so the full span requires exactly 12 per year.
    if not first or len(months) != (last - first + 1) * 12:
        return gap, None
    with localcontext() as ctx:
        ctx.prec = 160
        if (sum(q for q, _ in months.values()) != sum(q for q, _ in items.values())
                or sum(n for _, n in months.values()) != sum(n for _, n in items.values())
                or any(n % len(items) for _, n in months.values())):
            return gap, None
    peaks = []
    for year in range(first, last + 1):
        values = [months[f"{year:04}-{m:02}"][0] for m in range(1, 13)]
        high = max(values)
        if not high:
            return ("No positive units in at least one year. Verify coverage before comparing seasons.",
                    "至少一年没有正销量，请先确认记录覆盖范围。"), None
        peaks.append((values.index(high) + 1, high, values.count(high)))
    if all(count == 12 for _, _, count in peaks):
        en, zh = "Monthly units were flat within each year.", "每年各月销量持平。"
    elif any(count > 1 for _, _, count in peaks):
        en, zh = "A year has tied peaks. No unique peak can be established.", "有年份的最高销量并列，无法确定唯一峰值月份。"
    elif len({m for m, _, _ in peaks}) > 1:
        en, zh = "Annual peak months differ.", "各年销量峰值月份不一致。"
    else:
        m, latest, _ = peaks[-1]
        en = f"Units peaked in month {m} every year ({latest} in {last}-{m:02})."
        zh = f"每年销量峰值都在 {m} 月（{last} 年 {m} 月为 {latest}）。"
    return (f"All products in scope, {first}–{last}. {en} This does not establish individual product seasonality. "
            "Check selling days and promotions by product.",
            f"当前范围内全部商品（{first}–{last} 年）。{zh}不能据此认定单品季节性，请按商品核对在售天数和促销。"), panel


def _observations(available, items, title):
    """Give bounded descriptive context when a global inference is unavailable.

    Transaction groups can have different stocking periods. Do not turn these
    descriptive figures into a pairwise test, a forecast or a price elasticity.
    """
    gross = _points(available.get(("item", "gross")))
    if (not items or gross.keys() != items.keys() or ("item", "net") not in available
            or any(gross[k][1] != count for k, (_, count) in items.items())):
        return None
    with localcontext() as ctx:
        ctx.prec = 160
        if title == "Price":
            positive = [k for k, (v, _) in items.items() if v and gross[k][0]]
            leaders = sorted(positive, key=lambda k: -items[k][0])[:3]
            if len(leaders) < 2 or (len(leaders) == 3 and items[leaders[1]][0] == items[leaders[2]][0]):
                return None
            points = [(k, gross[k][0]/items[k][0], items[k][0]) for k in leaders[:2]]
            en = ", ".join(f"{k} ({v:.2f} per unit, {q} units)" for k, v, q in points)
            zh = "、".join(f"{k}（{v:.2f}，销量 {q}）" for k, v, q in points)
            return [f"In the retained data, positive sales / positive units for two volume leaders were {en}. "
                    "Check exposure before drawing a pricing conclusion.",
                    f"在当前保留行中，按正向销售额除以正销量核对两款高销量商品，{zh}。无法据此断定低价会带动销量。"]
        months = _points(available.get(("month", "units")), 240)
        if (len(months) < 2 or any(not re.fullmatch(r"[0-9]{4}-(?:0[1-9]|1[0-2])", m) for m in months)
                or any(sum(v[i] for v in months.values()) != sum(v[i] for v in items.values()) for i in (0, 1))):
            return None
        highest = max(v[0] for v in months.values())
        peaks = [m for m, v in months.items() if v[0] == highest]
        if not highest or len(peaks) != 1:
            return None
        return [f"Of {len(months)} observed months, {peaks[0]} had the most units ({highest}) across retained products. "
                "Periods may be partial. This cannot establish seasonality.",
                f"当前范围有记录的 {len(months)} 个月中，全部商品合计销量在 {peaks[0]} 最高（{highest}）。"
                "月份可能不完整，不能证明季节性。"]


def probe(result, metric, *, price: bool, season: bool):
    """Return one bilingual finding or evidence gap per request, plus extra evidence only."""
    if not price and not season:
        return [], []
    available = {(p["by"], p["metric"]): p for p in candidate_panels(result)}
    items = _points(available.get(("item", metric)))
    reason = None
    if (result.get("preparation") or {}).get("excluded"):
        reason = ("Some rows were excluded. Verify the removed records and reimport before comparing.",
                  "导入时排除了部分行，请核实排除记录并重新导入后再比较。")
    elif result.get("item_dates_aligned") is not True:
        reason = ("Verify dates and match product coverage. Missing dates do not imply zero sales.",
                  "请核实商品日期并对齐覆盖范围，缺日不能视作零销量。")
    elif metric not in ("units", "observed_units") or not items or len({n for _, n in items.values()}) != 1:
        reason = ("Complete comparable unit totals are needed for every product.",
                  "请核对全部商品销量及记录数量是否完整可比。")

    notes, panels = [], []
    for requested, title, cn, investigate, args in (
        (price, "Price", "价格关系", _price, (available.get(("item", "real_price")), result.get("issues", {}))),
        (season, "Seasonality", "季节性", _season, (available.get(("month", metric)),)),
    ):
        if requested:
            (en, zh), panel = (reason, None) if reason else investigate(items, *args)
            if reason and metric == "units" and (extra := _observations(available, items, title)):
                en, zh = extra[0] + " " + en, extra[1] + zh
            notes.append([f"{title} · {en}", f"{cn} · {zh}"])
            if panel:
                panels.append(panel)
    return notes, panels
