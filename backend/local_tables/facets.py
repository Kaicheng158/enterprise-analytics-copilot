"""Joint-grain evidence. Every contribution is made at its own source grain."""

from collections import defaultdict
from decimal import Decimal as D
import re

from .reader import check

ROLES = {
    "origin": "origincountry countryoforigin origin 起运国 原产国",
    "season": "season seasontype seasonlabel 季节 旺淡季",
    "util": "utilizationratepct utilization utilizationrate capacityutilization warehouseutilization 空间利用率 利用率",
    "prime": "isprimeorder primeorderflag isprime prime prime订单",
    "age": "age customerage 年龄 客户年龄",
    "payment": "paymentmethod paymenttype 支付方式",
    "zone": "deliveryzone shippingzone 配送分区",
}


def joint(*names):
    check(all(n and " × " not in n for n in names), "ambiguous")
    return " × ".join(names)


class Facets:
    def __init__(self, cube):
        self.cube = cube
        self.customers = defaultdict(set)
        self.members = defaultdict(set)
        self.annual = defaultdict(dict)
        self.owner = {}

    def observe(self, r, num, labels):
        put = self.cube.put
        if "amount" in r and "age" in r:
            age = num("age")
            check(age == int(age) and 0 <= age <= 125, "number")
            band = next(
                n
                for cutoff, n in ((25, "<25"), (35, "25–34"), (45, "35–44"), (55, "45–54"), (126, "55+"))
                if age < cutoff
            )
            dims = {"age": band}
            if r.get("segment"):
                dims["age_segment"] = joint(band, r["segment"])
            if r.get("payment"):
                dims["age_payment"] = joint(band, r["payment"])
            for dim, name in dims.items():
                put("sales", dim, name, num("amount"))
                put("mean_row", dim, name, num("amount"), 1)
                if r.get("client"):
                    self.members[dim, name].add(r["client"])
        if "inbound" in r and "origin" in r and "group" in r:
            for dim, name in (
                ("origin", r["origin"]),
                ("destination", r["group"]),
                ("lane", joint(r["origin"], r["group"])),
                ("route", joint(r["origin"], r["group"], r.get("mode"))),
            ):
                put("inbound", dim, name, num("inbound"))
                if "units" in r:
                    put("unit_inbound", dim, name, num("inbound"), num("units"))
                if "surcharge" in r:
                    put("surcharge", dim, name, num("surcharge"))
                    put("surcharge_pct", dim, name, num("surcharge") * 100, num("inbound"))
                if "duty" in r:
                    put("duty", dim, name, num("duty"))
                    put("duty_pct", dim, name, num("duty") * 100, num("inbound"))
                if "delay" in r:
                    put("delay", dim, name, num("delay"), 1)
                    put("late_pct", dim, name, 100 * int(num("delay") > 0), 1)
                if "ontime" in r:
                    put("on_time_pct", dim, name, num("ontime") * 100, 1)
        if "storage" in r and "season" in r:
            dims = {"season": joint(r["season"])}
            if "group" in r:
                dims["season_market"] = joint(r["group"], r["season"])
            for dim, name in dims.items():
                put("storage", dim, name, num("storage"))
                if "units" in r:
                    put("unit_storage", dim, name, num("storage"), num("units"))
                for field in ("util", "turnover"):
                    if field in r:
                        put(field, dim, name, num(field), 1)
                for i, k in enumerate((k for k in r if k.startswith("expense")), 1):
                    put("long_storage" if k == "expense_long" else "part_" + str(i), dim, name, num(k))
        if "delivery" in r and "prime" in r:
            flag = num("prime")
            check(flag in (0, 1), "number")
            name = "Prime" if flag else "Non-Prime"
            dims = {"service": name}
            if r.get("carrier"):
                dims["service_carrier"] = joint(name, r["carrier"])
            if r.get("zone"):
                dims["service_zone"] = joint(name, r["zone"])
            for dim, k in dims.items():
                put("delivery", dim, k, num("delivery"))
                put("mean_delivery", dim, k, num("delivery"), 1)
                for metric in ("duration", "delay", "score"):
                    if metric in r:
                        put(metric, dim, k, num(metric), 1)
                if "ontime" in r:
                    put("on_time_pct", dim, k, num("ontime") * 100, 1)

    def score(self):
        keys = ["mean_delivery", "duration", "on_time_pct", "score"]
        maps = [self.cube.data.get((k, "carrier"), {}) for k in keys]
        if not maps[0] or any(set(m) != set(maps[0]) for m in maps) or "∅" in maps[0]:
            return
        relative = []
        for j, counts in enumerate(maps):
            means = {k: a / b for k, (a, b, _) in counts.items()}
            low, high = min(means.values()), max(means.values())
            relative.append(
                {
                    k: (
                        D(50)
                        if low == high
                        else 100 * ((high - v) if j < 2 else (v - low)) / (high - low)
                    )
                    for k, v in means.items()
                }
            )
        for k in maps[0]:
            scores = [m[k] for m in relative]
            self.cube.put("balanced", "carrier", k, sum(scores) / 4)
            self.cube.put("budget", "carrier", k, (sum(scores) + 2 * scores[0]) / 6)

    def finish(self, balances):
        for (dim, name), clients in self.members.items():
            self.cube.put("people", dim, name, len(clients))
        for client, orders in self.customers.items():
            n = len(orders)
            band = "1" if n == 1 else "2–4" if n < 5 else "5–9" if n < 10 else "10+"
            sale, loss = balances[client]
            self.cube.put("people", "frequency", band, 1)
            self.cube.put("net", "frequency", band, sale - loss)
            self.cube.put("per_buyer", "frequency", band, sale - loss, 1)
            self.cube.put("return_pct", "frequency", band, loss * 100, sale)
        self.score()
        for item, records in self.annual.items():
            years = sorted({m[:4] for m in records})
            for y, z in zip(years, years[1:]):
                if int(z) - int(y) != 1:
                    continue

                def year(key):
                    values = [v for m, v in records.items() if m[:4] == key]
                    return list(map(sum, zip(*values))) if len(values) == 12 else []

                old, new = year(y), year(z)
                if not old or not new or min(old[0], new[0]) <= 0:
                    continue
                q, g, c = old
                n, h, d = new
                key = joint(item, y + " → " + z)
                for metric, value in dict(
                    sales_delta=h - g,
                    volume_effect=(n - q) * g / q,
                    price_effect=h - g * n / q,
                    profit_delta=h - d - g + c,
                    margin_volume=(n - q) * (g - c) / q,
                    cost_effect=c * n / q - d,
                ).items():
                    self.cube.put(metric, "bridge", key, value)


# Each feature declares its own valid dimensions and minimum evidence.
SLOTS = {
    "bridge": ("年度驱动|年度分解|驱动分解|annual drivers?|profit bridge", "bridge", "profit_delta"),
    "profile": (
        "画像|profiles?",
        "age age_segment age_payment frequency segment month population",
        "people",
    ),
    "age": (r"年龄|(?<![a-z])age(?![a-z])", "age", "people"),
    "segment": ("会员等级|loyalty", "age_segment", "people"),
    "frequency": ("订单频次|order frequency", "frequency", "per_buyer"),
    "origin": (r"起运国|原产地|起运地|(?<![a-z])origins?(?![a-z])", "origin", "inbound"),
    "destination": ("目的地|目的市场|destination", "destination", "inbound"),
    "mode": ("运输方式|运输模式|transport modes?|by mode", "mode", "unit_inbound"),
    "season": ("旺淡季|季节|seasons?", "season", "storage"),
    "market": ("市场|markets?", "season_market", "storage"),
    "util": ("利用率|utili[sz]ation", "season season_market", "util"),
    "prime": (r"(?<![a-z])prime(?![a-z])", "service service_carrier service_zone", "mean_delivery"),
    "carrier": ("承运商|carriers?", "carrier", "mean_delivery"),
    "ranking": (
        "综合评估|综合评价|综合排名|综合评分|overall assessment|scorecard",
        "carrier",
        "balanced",
    ),
}
IGNORE = r"和|与|及|按|分|的|、|，|,|\s|[？?]|请|分析|细分|对比|比较|如何|看看|呢|展开|明细|追问|情况|\b(?:and|for|by|with|show|compare|versus|vs|the|please|analysis|breakdown)\b"
DETAILS = {
    "duty": "关税|customs|duty",
    "delay": "延误|delays?",
    "duration": "时效|duration",
    "score": "满意度|satisfaction",
    "turnover": "周转率?|turnover",
    "repeat": "复购",
    "distance": "距离|distance",
    "profit": "利润影响|impact on profit",
}


def parse_request(text, prior):
    """Resolve all dimension terms without reading the result panels."""
    slots = set()
    # Remove the negated category first so it cannot count as both sides.
    text, off = re.subn(r"(?<!旺)淡季|(?<![a-z])off[- ]?peak(?![a-z])", " ", text)
    text, peak = re.subn(r"旺季|(?<![a-z])peak(?![a-z])", " ", text)
    if off or peak:
        check(off == peak == 1, "clarify")
        slots.add("season")
    text, other = re.subn(r"(?:非\s*|(?<![a-z])non[- ]?)prime(?![a-z])", " ", text)
    check(not other or other == 1 and re.search(r"(?<![a-z])prime(?![a-z])", text), "clarify")
    for slot, (expr, _, _) in SLOTS.items():
        text, n = re.subn(expr, " ", text)
        if n:
            slots.add(slot)
    if not slots.intersection(
        {
            "profile",
            "age",
            "frequency",
            "origin",
            "destination",
            "bridge",
            "season",
            "util",
            "prime",
            "ranking",
        }
    ):
        return None
    check(not (isinstance(prior, dict) and prior.get("restricted")), "clarify")
    required = set()
    for name, expr in DETAILS.items():
        text, n = re.subn(expr, " ", text)
        if n:
            required.add(name)
    text = (
        re.sub(r"客户|顾客|customers?|users?", " ", text)
        if slots & {"profile", "age", "frequency"}
        else text
    )
    if slots & {"season", "util"}:
        text = re.sub("仓储|仓库|warehouse|storage", " ", text)
    if "prime" in slots:
        text = re.sub("配送|delivery", " ", text)
    if slots & {"prime", "season", "util", "origin", "destination", "carrier"}:
        text = re.sub("成本|费用|costs?", " ", text)
    if slots == {"bridge"}:
        text = text.replace("分解", "")
    check(not re.sub(IGNORE, "", text), "clarify")
    family = [
        k
        for k, features in {
            "drivers": {"bridge"},
            "profiles": {"profile", "age", "segment", "frequency"},
            "routes": {"origin", "destination", "mode"},
            "seasonality": {"season", "market", "util"},
            "service": {"prime", "carrier", "ranking"},
        }.items()
        if slots <= features
    ]
    check(len(family) == 1, "clarify")
    return family[0], slots, required


def request(result, text, prior):
    parsed = parse_request(text, prior)
    if not parsed:
        return None
    topic, slots, required = parsed
    dims = set().union(*(SLOTS[s][1].split() for s in slots))
    if "profile" in slots:
        dims.update(("month", "population", "segment"))
        check(any(p["by"] in ("age", "segment", "frequency") for p in result["panels"]), "clarify")
    if {"age", "segment"} <= slots:
        dims = {"age_segment"}
    if {"origin", "destination"} <= slots:
        dims = {"route", "mode", "lane"} if "mode" in slots else {"lane"}
    if {"season", "market"} <= slots:
        dims = {"season_market"}
    if "mode" in slots and slots & {"origin", "destination"}:
        dims.add("route")
    if "prime" in slots and "carrier" in slots:
        dims = {"service_carrier"}
    panels = [p for p in result["panels"] if p["by"] in dims]
    if topic == "profiles":
        panels = [p for p in panels if p["by"] != "month" or p["metric"] in ("active", "new", "repeat")]
    if topic == "routes":
        panels = [p for p in panels if not p["metric"].startswith("linked_")]
    if "mode" in slots and ("origin" in slots or "destination" in slots):
        check(any(p["by"] == "route" for p in panels), "clarify")
    if "age" in slots:
        check(any(p["by"] in ("age", "age_segment", "age_payment") for p in panels), "clarify")
    if "frequency" in slots:
        check(any(p["by"] == "frequency" for p in panels), "clarify")
    if topic == "drivers":
        check(len({m[:4] for m, _, _, _ in result["cells"]}) == 2, "clarify")
        all_items = next(
            (p["groups"] for p in result["panels"] if p["metric"] == "profit" and p["by"] == "item"), 0
        )
        check(all_items and panels and all(p["groups"] == all_items for p in panels), "clarify")
    measures = {p["metric"] for p in panels}
    if "distance" in required:
        check(topic == "service", "clarify")
        required.remove("distance")
    if "profit" in required:
        check(topic == "routes", "clarify")
        required.remove("profit")
    check(required <= measures and all(SLOTS[s][2] in measures for s in slots), "clarify")
    check(not ("profile" in slots and not dims.intersection(p["by"] for p in panels)), "clarify")
    return dict(
        topic=topic,
        context=dict(topic=topic),
        panels=panels,
        **{k: result[k] for k in ("currency", "sources", "rows", "links", "issues")}
    )
