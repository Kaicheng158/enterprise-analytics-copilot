"""Select available evidence only. A question never supplies an expression or SQL."""

import re
from .outlook import annual
from .facets import request as facet_request
from .investigation import compile_scope, investigate
from .reader import Stop, check
from .ranking import bound_report, candidate_panels, check_basis, complete_metrics, limits_for

TOPICS = {
    "forecast": (
        "预测|forecast|predict",
        "mae_gross mae_returns mae_net wape_gross wape_returns wape_net estimate_gross estimate_returns estimate_net scenario_gross scenario_returns scenario_net",
        "method future",
    ),
    "warehouse": ("仓储|周转|warehouse|turnover", "storage unit_storage turnover", "quarter group"),
    "shipping": (
        "运输|关税|运费|freight|transport|landed",
        "inbound unit_inbound duty duty_pct delay on_time_pct linked_stock linked_dispatch",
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
        "people sales share_pct mean_row active new repeat buyer_pct pooled_pct",
        "segment month population",
    ),
    "region": (
        "地区|区域|国家|市场|各州|地域|market|region|state|countr",
        "net gross returns return_pct sales units share_pct",
        "group",
    ),
    "price": (
        "折扣|单价|定价|价格|price|discount",
        "list_price real_price discount_pct units",
        "month item",
    ),
    "volume": (
        "销量|数量|件数|volume|quantity",
        "observed_units modeled_units residual driver_audience driver_conversion driver_frequency driver_basket units",
        "month item",
    ),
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


FOCUS = {
    "month": r"按月|月度|monthly|by month",
    "year": r"按年|年度|yearly|by year",
    "item": r"按商品|分商品|按产品|by (?:product|item)",
    "group": r"分市场|按市场|按地区|by (?:region|market)",
    "method": r"回测|误差|backtests?|errors?",
    "future": r"未来情景|情景|scenarios?",
    "category": r"按品类|按类别|by category",
    "segment": r"按客群|分层|by segment",
    "quarter": r"按季度|quarterly",
    "carrier": r"按承运商|by carrier",
    "mode": r"按运输方式|by mode",
    "band": r"各区间|by band",
    "population": r"退回分母|分母|denominators?",
    "components": r"分项|各项成本|components?",
    "basis": r"客单价|每单金额|order value",
    "factor": r"驱动因素|各因素|factors?",
    "contrast": r"反例|取舍|tradeoffs?|counterexamples?",
    "path": r"变化轨迹|各期明细|trajectories",
}


def followup(text, previous):
    if not isinstance(previous, dict) or not previous.get("topics"):
        return None
    for name, expr in FOCUS.items():
        if re.fullmatch(
            r"(?:请|再|看|展开|对比|show |compare )*(?:"
            + expr
            + r")(?:展开|分析|看看|呢|明细|对比| details)?[?？]?",
            text,
        ):
            return name
    return None


def answer(result, question, previous=None):
    check_basis(result, question)
    report = _answer(complete_metrics(result), question, previous)
    report = bound_report(report, orders={})
    item = any(p["by"] == "item" or p.get("series") == "item" for p in report["panels"])
    limits = limits_for(result, "item" if item else None)
    return dict(report, ranking_limits=limits) if limits else report


def _answer(result, question, previous):
    text = question.strip().lower()
    check(text and len(text) <= 240, "question")
    projection = annual(result, text, previous)
    if projection:
        return projection
    custom = facet_request(result, text, previous)
    if custom:
        return custom
    focus = followup(text, previous)
    scope = None if focus else compile_scope(result, text, previous)
    if scope:
        return investigate(result, scope)
    inherited = previous.get("topics", []) if isinstance(previous, dict) else []
    if isinstance(previous, dict):
        previous = previous.get("topic")
    check(
        not re.search(r"不要|排除|不含|扣除|仅看|excluding|except|without|only |[<>=%]|\d", text),
        "clarify",
    )
    hits = [t for t, (pattern, _, _) in TOPICS.items() if re.search(pattern, text)]
    if focus or (inherited and re.fullmatch(r"展开|继续|依据|明细|more(?: details)?|evidence", text)):
        hits = inherited.copy()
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
    if any(t in hits for t in ("delivery", "warehouse", "shipping")):
        check(not re.search(r"销售|收入|sales|revenue|gmv|退货|returns?|距离|distance", text), "clarify")
        if re.search("利润|profit", text):
            check("shipping" in hits and re.search("影响|impact", text), "clarify")
        if "region" in hits:
            check("warehouse" in hits, "clarify")
        check(
            all(t in ("delivery", "warehouse", "shipping", "sales", "cost", "region") for t in hits),
            "clarify",
        )
        hits = [t for t in hits if t in ("delivery", "warehouse", "shipping")]
    # A named breakdown must supply evidence at its own grain.
    if "item" in hits and "volume" in hits:
        check(any(p["by"] == "item" and p["metric"] == "units" for p in result["panels"]), "clarify")
        hits.remove("volume")
    if "sales" in hits and any(t in hits for t in ("region", "item", "customers")):
        check(not re.search("利润|profit|趋势|trend", text), "clarify")
        hits.remove("sales")
    output = []
    for t in hits:
        _, measures, dims = TOPICS[t]
        # Business recommendations cross-check measures by product. A
        # per-measure display slice can omit a leader on a different measure.
        panels = candidate_panels(result) if t == "business" else result["panels"]
        available = [
            p for p in panels if p["metric"] in measures.split() and p["by"] in dims.split()
        ]
        if t in ("warehouse", "cost"):
            prefix = "part_" if t == "warehouse" else "expense_"
            parts = [
                p for p in result["panels"] if p["metric"].startswith(prefix) and p["by"] in dims.split()
            ]
            measures = " ".join([measures] + [p["metric"] for p in parts])
            available.extend(parts)
        if t == "forecast":
            for p in result["panels"]:
                if p["metric"].startswith("scenario_") and p not in available:
                    measures += " " + p["metric"]
                    available.append(p)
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
            # A missing category must not invalidate an independent, complete segment comparison.
            available = [p for p in available if p["groups"] == len(p["rows"])]
        if not available:
            raise Stop("clarify")
        for panel in sorted(
            available, key=lambda p: (dims.split().index(p["by"]), measures.split().index(p["metric"]))
        ):
            if panel not in output:
                output.append(panel)
    for panel in result.get("series", []):
        dimension = panel["series"]
        match = (
            (
                dimension == "item"
                and ("item" in hits or ("sales" in hits and panel["metric"] in ("sales", "profit")))
            )
            or (dimension == "segment" and "customers" in hits)
            or (dimension == "mix" and "region" in hits)
            or (dimension == "market_quarter" and "warehouse" in hits)
        )
        if match:
            output.append(panel)
    if not focus:
        for pattern, measures in (
            (r"销售|收入|sales|gmv|revenue", {"net", "gross", "sales"}),
            (r"退货|冲销|returns?", {"returns"}),
            (r"评分|满意度|satisfaction|rating", {"score"}),
            (r"关税|customs", {"duty"}),
        ):
            if re.search(pattern, text):
                check(any(p["metric"] in measures for p in output), "clarify")
    if focus:

        def selected(panel):
            m = panel["metric"]
            if focus == "path":
                return "series" in panel
            if focus == "factor":
                return m.startswith("driver_") or m == "residual"
            if focus == "basis":
                return m == "basket"
            if focus == "components":
                return m.startswith(("expense_", "part_"))
            if focus == "contrast":
                return m in ("profit", "margin_pct", "score", "sales", "units") and panel["by"] in (
                    "item",
                    "category",
                    "segment",
                )
            return panel["by"] == focus or panel.get("series") == focus

        output = [p for p in output if selected(p)]
    check(output, "clarify")
    return dict(
        topic=hits[0],
        context={"topic": hits[0], "topics": hits, "focus": focus},
        panels=output,
        currency=result["currency"],
        sources=result["sources"],
        rows=result["rows"],
        links=result["links"],
        issues=result["issues"],
    )
