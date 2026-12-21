"""Resolve fully bound analytical roles, never discard a free filter or unrecognized term."""

from decimal import Decimal
import re
from .plan import answer
from .reader import check

# A role must resolve at its own grain. Grammatical connectors do not license a second measure.
ROLES = {
    "list": r"list prices?|标价",
    "paid": r"(?:actual |realized )?selling prices?|成交价",
    "year": r"year[ -]over[ -]year|annual change|年度变化|年度同比",
    "sales": r"sales|revenue|gmv|销售额|营收",
    "profit": r"profits?|利润",
    "drivers": r"drivers?|factors?|驱动因素|驱动|因素",
    "volume": r"quantity|volume|销量|数量",
    "components": r"components?|breakdown|分项|构成",
    "cost": r"costs?|费用|成本",
    "frequency": r"order frequency|订单频次",
    "customer": r"customers?|buyers?|客户|买家",
    "ticket": r"average order (?:value|amount)|客单价|平均(?:每单|订单)(?:金额|价值)",
    "item": r"items?|products?|商品|产品",
    "trend": r"trends?|over time|趋势",
    "score": r"ratings?|satisfaction|评分|满意度",
    "price": r"prices?|pricing|价格|单价",
    "age": r"ages?|年龄",
    "membership": r"loyalty(?: levels?)?|membership|会员等级",
    "region": r"regions?|regional|markets?|地区|市场",
    "mix": r"category mix|品类结构",
    "contrast": r"counterexamples?|trade[ -]?offs?|反例|取舍",
    "action": r"recommend(?:ations?)?(?: actions?)?|经营建议|行动建议|建议",
    "origin": r"origins?|原产地|起运国",
    "destination": r"destinations?|目的地|目的市场",
    "mode": r"transport(?:ation)? modes?|运输方式",
    "season": r"seasons?|seasonal|季节",
    "storage": r"warehouse|storage|仓储",
    "util": r"utili[sz]ation|利用率",
    "turnover": r"turnover|周转率",
    "carrier": r"carriers?|承运商",
    "duration": r"duration|delivery time|时效",
}
GLUE = re.compile(
    r"\b(?:and|compare|the|by|show|calculate|describe|break down|what|how|did|does|were|are|for)\b"
    r"|计算|分析|比较|按|与|及|和|的|看看|如何|[、，,\s?？。]"
)


def consume(text):
    slots = set()
    for name, pattern in ROLES.items():
        text, count = re.subn(r"(?<![a-z])(?:" + pattern + r")(?![a-z])", " ", text)
        if count:
            slots.add(name)
    if "year" in slots:
        text = re.sub(r"\bchange\b", "", text)
    return slots if not GLUE.sub("", text) else set()


COMMENTARY = re.compile(
    r"\b(?:explain|review|evaluate|identify|examine|discuss|explore|analy[sz]e|please|comment|insights?|"
    r"what|how|you|we|can|could|get|their|these|both|draw|find|gain|change[sd]?|changing|"
    r"the|a|and|of|on|in|from|with|by|about|provide|make|give|for|to|management)\b"
    r"|[,\s?，。？、]|分析|如何|有哪些|哪些|变化|趋势变化|获得|洞察|从|的|和|与|及|建议给管理层"
)


def diagnostic(text):
    """Interpret analytical roles only when all other words are grammatical framing."""
    roles = set()
    for key in ("sales", "profit", "volume", "drivers", "price", "cost", "trend", "action"):
        text, n = re.subn(r"(?<![a-z])(?:" + ROLES[key] + r")(?![a-z])", " ", text)
        if n:
            roles.add(key)
    # A stated count must agree with the requested measures.
    if "drivers" in roles and len(roles - {"drivers", "trend"}) == 2:
        text = re.sub(r"\btwo\b", " ", text)
    return roles if not COMMENTARY.sub("", text) else set()


def perspective_task(text):
    # Segment only on observed attributes. A named value cannot be dropped from the request.
    dimension = re.fullmatch(
        r"(?:(?:segment|analyze|analyse|explore|compare|the|profile)\s+)*"
        r"(customers?|products?|items?|geographic(?:al)?|regional)"
        r"(?:\s+(?:data|segments?|groups?|segmentation))?"
        r"(?:\s+and\s+(?:share|provide|give|extract)\s+insights?)?", text)
    if dimension and re.search(r"\b(?:segment\w*|geographic\w*|regional|groups?)\b", text):
        key = dimension[1]
        if key.startswith("customer"):
            return "customer profiles"
        if key.startswith(("product", "item")):
            return "products"
        return "market"
    # A perspective selects a validated dimension, never a specific customer or market.
    perspective = re.fullmatch(
        r"(?:extract|provide|give|find|show)?\s*(?:additional |other )?insights?\s+"
        r"(?:from|by|for|on)\s+(?:a |the )?(customers?|products?|items?|countries|country|markets?)"
        r"(?:\s+perspective)?", text)
    if not perspective:
        perspective = re.fullmatch(r"(?:show |provide )?(customer|product|item|country|market) insights?", text)
    if perspective:
        subject = perspective[1]
        if subject.startswith("customer"):
            return "customers"
        if subject.startswith(("product", "item")):
            return "products"
        return "market"
    if re.fullmatch(r"(?:(?:any|other|analysis|that|you|can|make|think|of|find|insights?)\s*)+", text) and re.search(
            r"\bother\b", text):
        return "other"
    return None


def separate_task(text):
    """Prove that an entire clause names an independent business objective."""
    text = text.casefold()
    # A named missing measure belongs to its own analytical objective.
    # Keep the full original query for execution so the gap stays visible.
    head = re.fullmatch(r"(.+?)\s+and\s+missing\s+[a-z]+", text)
    if head and consume(head[1]):
        return True
    return bool(consume(text) or diagnostic(text) or perspective_task(text))


def compositional(result, query):
    text = query.casefold()
    if re.search(r"\bforecast\b|预测", text):
        # Preserve the explicit range; the calendar planner verifies both endpoints.
        if re.search(r"\busing (?:several|multiple) methods\b|使用多种方法", text):
            check(re.search(r"\d", text), "clarify")
            return answer(result, text), None
        return None
    task = perspective_task(text)
    if task == "other":
        for key, request in (("basket", "orders"), ("margin_pct", "cost"), ("score", "products")):
            if any(p["metric"] == key for p in result["panels"]):
                return answer(result, request), None
        check(False, "clarify")
    if task:
        return answer(result, task), None
    diagnostic_roles = diagnostic(text)
    if "drivers" in diagnostic_roles:
        if diagnostic_roles == {"price", "drivers"}:
            return resolve(result, {"price", "drivers"})
        if diagnostic_roles == {"cost", "drivers"}:
            return resolve(result, {"cost", "drivers"})
        if diagnostic_roles == {"volume", "drivers"}:
            return resolve(result, {"volume", "drivers"})
        if {"sales", "profit", "drivers"} <= diagnostic_roles:
            check(diagnostic_roles <= {"sales", "profit", "trend", "drivers"}, "clarify")
            r = answer(result, "sales and profit")
            keys = {(p["metric"], p["by"]) for p in r["panels"]}
            check({("sales", "month"), ("profit", "month")} <= keys, "clarify")
            extra, _ = resolve(result, {"year", "sales", "profit"})
            return r, dict(text="Annual decomposition / 年度分解", report=extra)
    if diagnostic_roles == {"action"}:
        return answer(result, "recommendations"), None
    roles = consume(text)
    if not roles:
        return None

    return resolve(result, roles)


def resolve(result, roles):
    def tool(query, required, focus=None):
        r = answer(result, query)
        if focus:
            r = answer(result, focus, r["context"])
        keys = {p["metric"]+"."+p["by"] for p in r["panels"]}
        check(set(required.split()) <= keys, "clarify")
        return r, None

    if "year" in roles and roles & {"sales", "profit"} and roles <= {"sales", "profit", "year"}:
        return tool("profit bridge", "sales_delta.bridge profit_delta.bridge")
    if roles and roles <= {"list", "paid"}:
        return tool("price", "list_price.month real_price.month")
    if roles == {"cost", "drivers"}:
        return tool("cost", "cost.month unit_cost.month expense_1.month")
    if roles == {"price", "drivers"}:
        return tool("price", "list_price.month real_price.month discount_pct.month")
    if roles == {"cost", "components"}:
        return tool("cost", "expense_1.month", "components")
    if "action" in roles and len(roles) > 1 and "contrast" not in roles:
        # A proposed action cannot replace a requested diagnostic.
        primary = resolve(result, roles - {"action"})
        check(primary and not primary[1], "clarify")
        action = answer(result, "recommendations")
        dims = {p["by"] for p in primary[0]["panels"]}
        check(any(p["by"] in dims for p in action["panels"]), "clarify")
        return primary[0], dict(text="Recommendations / 经营建议", report=action)
    if roles == {"volume", "drivers"}:
        return tool("volume", "observed_units.month modeled_units.month residual.month")
    if roles == {"customer", "frequency"}:
        return tool("order frequency", "people.frequency per_buyer.frequency")
    if roles == {"ticket"}:
        report, _ = tool("orders", "basket.band", "order value")
        band = report["panels"][0]
        check(band["groups"] == len(band["rows"]) and band["value"] is not None, "clarify")
        total = sum(row[2] for row in band["rows"])
        overall = dict(metric="basket", by="population", value=band["value"], groups=1,
                       rows=[["all_orders", band["value"], total, None, None]])
        return dict(report, panels=[overall, *report["panels"]]), None
    if roles == {"item", "trend"}:
        r = answer(result, "products")
        check(any(p.get("series") == "item" for p in r["panels"]), "clarify")
        return r, None
    if roles == {"age", "membership"}:
        return tool("age and loyalty", "people.age_segment")
    if "item" in roles and roles & {"price", "score"} and roles <= {"item", "sales", "price", "score"}:
        needs = {"sales": "sales.item", "price": "list_price.item", "score": "score.item"}
        return tool("product", " ".join(needs[k] for k in roles if k != "item"))
    if {"region", "mix"} <= roles <= {"region", "mix", "sales"}:
        r, _ = tool("地区构成", "sales.group")
        check(any(p.get("series") == "mix" for p in r["panels"]), "clarify")
        return r, None
    if roles == {"action", "contrast"}:
        r = answer(result, "recommendations")
        # A trade-off requires the leader under one measure to lose under another.
        ranked = [p for p in r["panels"] if p["metric"] in
                  ("profit", "margin_pct", "score", "sales", "units") and len(p["rows"]) > 1]
        check(any(
            a["by"] == b["by"] and a["metric"] != b["metric"] and a["rows"] and b["rows"]
            and a["rows"][0][1] is not None and b["rows"][0][1] is not None
            and any(row[0] == a["rows"][0][0] and row[1] is not None
                    and Decimal(row[1]) < Decimal(b["rows"][0][1]) for row in b["rows"])
            for a in ranked for b in ranked
        ), "clarify")
        return r, None
    if {"origin", "destination"} <= roles <= {"origin", "destination", "mode", "cost"}:
        if "mode" in roles:
            return tool("origin and destination by mode", "inbound.route unit_inbound.route")
        return tool("origin and destination", "inbound.lane")
    if {"season", "storage"} <= roles <= {"season", "storage", "cost", "turnover", "util"}:
        needs = roles & {"turnover", "util"}
        return tool("seasons", "storage.season " + " ".join(k+".season" for k in needs))
    if "carrier" in roles and len(roles)>1 and roles <= {"carrier", "cost", "duration", "score"}:
        needs = {"cost": "mean_delivery", "duration": "duration", "score": "score"}
        return tool("delivery", " ".join(needs[k]+".carrier" for k in roles if k != "carrier"), "by carrier")
    return None
