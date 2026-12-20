"""Select available evidence only. A question never supplies an expression or SQL."""

import re
from .investigation import compile_scope, investigate
from .reader import Stop, check

TOPICS = {
    "forecast": (
        "预测|forecast|predict",
        "mae_gross mae_returns mae_net wape_net estimate_gross estimate_returns estimate_net scenario_gross scenario_returns scenario_net",
        "method future",
    ),
    "warehouse": ("仓储|周转|warehouse|turnover", "storage unit_storage turnover", "quarter group"),
    "shipping": (
        "运输|关税|运费|freight|transport|landed",
        "inbound unit_inbound duty_pct delay on_time_pct linked_stock linked_dispatch",
        "mode",
    ),
    "delivery": (
        "配送|承运|满意度|delivery|carrier",
        "delivery mean_delivery on_time_pct duration delay score",
        "carrier month",
    ),
    "orders": ("订单|每单|basket|orders?", "orders basket", "band"),
    "customers": (
        "客户|用户|复购|客群|customer|segment",
        "people sales mean_row active new repeat buyer_pct pooled_pct",
        "segment month population",
    ),
    "region": (
        "地区|区域|国家|市场|各州|地域|market|region|state|countr",
        "net gross returns return_pct sales units",
        "group",
    ),
    "price": ("折扣|单价|定价|价格|price|discount", "list_price real_price units", "month item"),
    "volume": ("销量|数量|件数|volume|quantity", "observed_units modeled_units units", "month item"),
    "cost": ("成本|cost", "cost unit_cost profit margin_pct", "month item"),
    "item": (
        "商品|产品|品类|评分|sku|product|item|rating",
        "sales units score list_price net gross returns return_pct",
        "item category",
    ),
    "business": (
        "建议|策略|recommend|strategy",
        "profit sales cost units score mean_row margin_pct",
        "item category segment",
    ),
    "sales": (
        "销售|收入|利润|退货|趋势|营收|交易额|sales|revenue|gmv|profit|returns?|trend",
        "sales profit gross returns net margin_pct",
        "month year",
    ),
}


def answer(result, question, previous=None):
    text = question.strip().lower()
    check(text and len(text) <= 240, "question")
    scope = compile_scope(result, text, previous)
    if scope:
        return investigate(result, scope)
    if isinstance(previous, dict):
        previous = previous["topic"]
    check(
        not re.search(r"不要|排除|不含|扣除|仅看|excluding|except|without|only |[<>=%]|\d", text),
        "clarify",
    )
    hits = [t for t, (pattern, _, _) in TOPICS.items() if re.search(pattern, text)]
    if not hits and previous in TOPICS and re.search("继续|展开|依据|明细|detail|evidence|more", text):
        hits = [previous]
    check(hits, "clarify")
    available_metrics = {p["metric"] for p in result["panels"]}
    if re.search("退货|退款|冲销|refund|returns?", text):
        check("returns" in available_metrics, "clarify")
    if "orders" in hits and "volume" in hits:
        check("orders" in available_metrics, "clarify")
        hits.remove("volume")
    if re.search("评分|满意度|rating|satisfaction", text):
        check("score" in available_metrics, "clarify")
    if "delivery" in hits or "warehouse" in hits or "shipping" in hits:
        hits = [t for t in hits if t in ("delivery", "warehouse", "shipping")]
    output = []
    for t in hits:
        _, measures, dims = TOPICS[t]
        available = [
            p for p in result["panels"] if p["metric"] in measures.split() and p["by"] in dims.split()
        ]
        if t in ("warehouse", "cost"):
            prefix = "part_" if t == "warehouse" else "expense_"
            parts = [
                p for p in result["panels"] if p["metric"].startswith(prefix) and p["by"] in dims.split()
            ]
            measures = " ".join([measures] + [p["metric"] for p in parts])
            available.extend(parts)
        if t == "forecast":
            check(any(p["metric"] == "mae_net" for p in available), "clarify")
        if t == "customers" and any(p["by"] == "segment" for p in available):
            available = [p for p in available if p["by"] == "segment"]
        if t == "customers" and not any(p["metric"] in ("people", "active") for p in available):
            available = []
        if t == "item" and not any(p["by"] == "item" for p in available):
            available = []
        if t == "volume" and not any(p["metric"] == "observed_units" for p in available):
            available = [p for p in available if p["metric"] == "units"]
        if t == "price" and not any("price" in p["metric"] for p in available):
            available = []
        if (
            t == "sales"
            and re.search("profit|利润", text)
            and not any(p["metric"] == "profit" for p in available)
        ):
            raise Stop("clarify")
        if t == "business" and available:
            available = [p for p in available if p["by"] in ("category", "segment")] or available
        if not available:
            raise Stop("clarify")
        for panel in sorted(
            available, key=lambda p: (dims.split().index(p["by"]), measures.split().index(p["metric"]))
        ):
            if panel not in output:
                output.append(panel)
    check(output, "clarify")
    return dict(
        topic=hits[0],
        context={"topic": hits[0]},
        panels=output,
        currency=result["currency"],
        sources=result["sources"],
        rows=result["rows"],
        links=result["links"],
        issues=result["issues"],
    )
