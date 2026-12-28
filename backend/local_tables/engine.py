"""Evidence builders for additive, ratio, entity and time-series questions."""

import calendar
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
import math
import re
import unicodedata

from backend.datasets.column_roles import POLICY, evidence
from .ranking import INLINE_ITEMS, PREVIEW_ROWS, bound_panel
from .series import Series
from .recent_observations import Recent
from .facets import Facets, ROLES
from .import_index import OrderIndex
from .reader import ExcelDate, MAX_COLS, MAX_ROWS, Stop, check, tables

D = Decimal
_NUMBER = re.compile(r"[+-]?(?:\d{1,17}(?:\.\d{0,20})?|\.\d{1,20})(?:[eE][+-]?\d{1,2})?")


def number(raw):
    check(_NUMBER.fullmatch(raw), "number")
    value = D(raw)
    check(value.is_finite() and abs(value) < 10**16, "number")
    return value


def display(value):
    if value is None:
        return None
    return str(D(value).quantize(D(".01"), rounding=ROUND_HALF_UP))


def quantity(value):
    """Preserve supplied precision, including fractional and modeled quantities."""
    if value is None:
        return None
    rounded = display(value)
    return rounded if D(rounded) == value else format(value, "f")


@lru_cache(maxsize=20000)
def day(raw):
    try:
        if "/" in raw:
            m, d, y = map(int, raw.split(" ")[0].split("/"))
            return date(y, m, d)
        if "-" in raw:
            return date.fromisoformat(raw[:10])
        n = number(raw)
        check(60 < n < 200000, "calendar")
        return date(1899, 12, 30) + timedelta(days=int(n))
    except (ValueError, OverflowError):
        raise Stop("calendar") from None


def key(name):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", name).casefold())


FIELDS = {
    **ROLES,
    "date": "day date month period orderdate invoicedate recorddate shipdate 日期 月份 订单日期",
    "group": "region area country market destinationmarket customerstate state 地区 区域 国家 市场",
    "item": "product productsku sku skuid stockcode productid productcode item 商品 产品 商品编号",
    "category": "category productcategory categoryname 品类 类别",
    "units": "quantity qty units salescount unitssold shipmentqtyunits shipmentquantityunits unitsstored 数量 销量 件数",
    "amount": "sales revenue salesamount orderamount 营收 销售额 订单金额",
    "price": "price unitprice productprice 单价 商品单价",
    "list": "originalprice listprice 原价 标价",
    "discount": "discount discountrate 折扣 折扣率",
    "client": "customerid customerkey buyerid clientid 客户编号 客户id",
    "segment": "customerloyaltylevel loyaltylevel segment customergroup 客群 会员等级",
    "order": "invoice invoiceno orderid ordernumber 订单号",
    "score": "rating productrating score customersatisfactionscore 评分 满意度",
    "audience": "users visitors totalusers totalplatformusers 访客数 用户数",
    "conversion": "conversionrate payratio payerconversion 支付率 转化率",
    "frequency": "repurchaserate purchasefrequency frequency 频次 复购率",
    "basket": "unitsperorder itemsperorder 每单件数",
    "shipment": "shipmentid 运单号",
    "stock": "warehouserecordid inventoryid 库存编号",
    "dispatch": "deliveryid 配送编号",
    "mode": "transportmode shippingmode 运输方式",
    "carrier": "carrier carriername 承运商",
    "surcharge": "fuelsurcharge fuelsurchargefee 燃油附加费",
    "reported_unit_cost": "costperunit unitcost costperitem 单位成本 单件成本",
    "inbound": "totallandedcost totalinboundcost inboundcost totalshippingcost totaltransportcost 运输成本",
    "duty": "customsduty duty tariff 关税",
    "storage": "totalwarehousecost totalstoragecost 仓储成本",
    "delivery": "deliverycost shippingcost 配送成本",
    "turnover": "inventoryturnoverrate turnoverrate 周转率",
    "ontime": "ontimeflag ontimedeliveryflag ontime 准时",
    "delay": "delaydays deliverydelaydays 延迟天数",
    "duration": "actualdeliverydays 配送天数",
    "declared": "unitdeclaredvalue declaredvalue 申报单价",
}
ALIASES = {word: role for role, words in FIELDS.items() for word in words.split()}


MONEY = {"surcharge", "reported_unit_cost", "amount", "price", "list", "storage", "inbound", "delivery", "declared", "expense", "duty"}
MONEY_NAMES = {alias for alias, role in ALIASES.items() if role in MONEY}
# Strip only explicit currency affixes around a known measure. Other metadata
# must never supply a currency for the entire report.
_CURRENCY = rf"(?:usdollars?|{POLICY['compact_code']}|美元|美金|欧元|人民币)"
CURRENCY_AFFIX = re.compile(rf"^{_CURRENCY}|{_CURRENCY}$")


# In the ListPrice contract only, costs have a declared basis. Other table
# families (notably freight and warehousing) retain their own field meanings.
_PRICE_COSTS = {
    **{k: "expense_unit" for k in FIELDS["reported_unit_cost"].split()},
    "materialcost": "expense_material", "materialcostperunit": "expense_material",
    "单件材料成本": "expense_material",
    "totalcost": "expense_line", "linecost": "expense_line", "整行成本": "expense_line",
    "orderfee": "expense_order", "整单费用": "expense_order",
    # The name alone does not confirm allocation or occurrence frequency.
    "orderfees": "expense_order_pending", "订单手续费": "expense_order_pending",
}
_LINE_AMOUNTS = {"expense_line", "expense_order"}


_REFUND_AMOUNTS = {
    "refundamount", "settledrefundamount", "refund", "退款金额", "退款", "returnamount",
    "退货金额", "退单金额", "退货款", "销退金额", "returns", "salesreturns", "salesreturnamount",
}
_ORDER_KEYS = {
    "order", "orderno", "ordercode", "orderref", "orderreference", "orderkey", "ordernum",
    "订单编号", "订单编码", "订单id", "订单单号", "订单号码", "订单流水号", "订单序号", "订单代码",
}
# Only suspect monetary fields block the pricing estimate. Shipping mode,
# feedback and other descriptive fields are not costs.
_PENDING_CHARGE = re.compile(
    r"(?:.*(?:charges?|commissions?)|shipping|freight|postage|orderfees?(?:incl|excl|with|without)tax"
    r"|.*(?:订单费|运费|物流费|运输费|平台费|配送费|服务费|佣金|抽成))(?:amount|total|rate|金额|合计|率)?$"
)


def fee_order_key(raw):
    """A potential collision holds fees for review. Never consolidate the rows."""
    return unicodedata.normalize("NFKC", raw).strip().casefold()


def measure_key(name, normalized, *, pricing=False):
    bare = CURRENCY_AFFIX.sub("", normalized)
    monetary = (bare in MONEY_NAMES or bare.endswith(("cost", "fee"))
                or (pricing and (bare in _PRICE_COSTS or bare in _REFUND_AMOUNTS
                                  or _PENDING_CHARGE.fullmatch(bare))))
    # Retain the currency evidence even when case folding obscures word boundaries.
    affixes = CURRENCY_AFFIX.findall(normalized) if monetary else []
    codes = ["usd" if a in ("usdollar", "usdollars") else a for a in affixes]
    hint = evidence(" ".join([name, *codes]))
    # Inspect before discarding unrecognized headers. Otherwise an explicit
    # amount in thousands can disappear and the price × units path takes over.
    if not monetary and normalized not in ALIASES:
        candidate = (
            hint.role == "revenue" or "cost" in bare or "fee" in bare
            or any(bare.startswith(word) or bare.endswith(word) for word in MONEY_NAMES)
        )
        if candidate:
            check(not hint.issue and not hint.symbol, "currency")
            check(not hint.unit, "schema")
    return (bare if monetary else normalized), hint


def _pricing_role(k, role, index):
    """Keep the units in the source map so all views share the same basis."""
    if k in _PRICE_COSTS:
        return _PRICE_COSTS[k]
    if (role in {"expense", "inbound", "delivery", "storage", "surcharge", "duty"}
            or "cost" in k or "成本" in k or "费用" in k
            or k.endswith("fees") or "手续费" in k
            or re.search("fees?(per|amount|total|rate)", k)):
        # A charge per case or an unidentified fee cannot be treated as per unit.
        raise Stop("cost_basis")
    if _PENDING_CHARGE.fullmatch(k):
        return "expense_pending_" + str(index)
    if k in _ORDER_KEYS:
        return "order"
    if k in {"recordid", "记录号", "记录编号"}:
        return "record_id"
    if "refund" in k or "退款" in k or k in _REFUND_AMOUNTS:
        # The legacy path never infers refund settlement or gross/net basis.
        return "refund_" + str(index)
    return role


def schema(names):
    fields, currencies = {}, set()
    pricing = any(ALIASES.get(CURRENCY_AFFIX.sub("", key(name))) == "list" for name in names)
    for i, name in enumerate(names):
        k = key(name)
        if not k:
            continue
        k, hint = measure_key(name, k, pricing=pricing)
        role = ALIASES.get(k)
        if not role:
            if k.endswith("discount"):
                role = "discount"
            elif k.endswith("perpurchase"):
                role = "basket"
            elif k.startswith("shipment") and k.endswith("units"):
                role = "units"
            elif k.endswith("cost") or k.endswith("fee"):
                role = "expense"
        if pricing:
            role = _pricing_role(k, role, i)
        if role in MONEY or (pricing and (k in _PRICE_COSTS or k in _REFUND_AMOUNTS
                                          or _PENDING_CHARGE.fullmatch(k))):
            check(not hint.issue and (not hint.symbol or hint.unit), "currency")
            if hint.unit:
                currencies.add(hint.unit)
            if pricing and k in _PRICE_COSTS:
                check(role not in fields and not re.search("[%‰]", unicodedata.normalize("NFKC", name)), "cost_basis")
            elif role == "amount":
                check(not hint.incompatible_amount and hint.role in ("", "revenue"), "schema")
            elif role in ("delivery", "storage", "inbound", "price", "list", "reported_unit_cost", "surcharge"):
                check(not re.search("[%‰]", unicodedata.normalize("NFKC", name)), "schema")
        if role in ("discount", "expense"):
            role += str(i)
        if role:
            check(role not in fields, "ambiguous")
            fields[role] = i
    check(not {"amount", "list"} <= fields.keys(), "ambiguous")
    if "list" in fields:
        costs = {role for role in fields if role.startswith("expense")}
        check("expense_line" not in costs or len(costs) == 1, "cost_basis")
        check(not {"expense_order_pending", "expense_order"} <= costs, "cost_basis")
        check(not {"expense_material", "expense_unit"} <= costs, "cost_basis")
    if "storage" in fields:
        for field, pos in list(fields.items()):
            if field.startswith("expense"):
                name = CURRENCY_AFFIX.sub("", key(names[pos]))
                if name in ("longtermstoragefee", "longtermstoragecost", "长期仓储费"):
                    check("expense_long" not in fields, "ambiguous")
                    del fields[field]
                    fields["expense_long"] = pos
        fields = dict(sorted(fields.items(), key=lambda pair: pair[1]))
    if "surcharge" in fields:
        check("inbound" in fields, "schema")
    if "reported_unit_cost" in fields:
        check("units" in fields and len(fields.keys() & {"storage", "delivery", "inbound"}) == 1, "schema")
    check(len(currencies) <= 1, "currency")
    return fields, next(iter(currencies), "¤")


# Match the measure map used for cleaned numeric exports. Date, identifier
# and dimension columns retain their source values, including Excel serials.
_MEASURES = MONEY | {"units", "score", "audience", "conversion", "frequency", "basket",
                     "turnover", "delay", "duration", "ontime", "util", "age", "prime"}


def numeric_columns(fields):
    return {i for role, i in fields.items() if role in _MEASURES or role.startswith(("discount", "expense"))}


def measure_positions(fields, header):
    # Refund dates can also carry a refund_* role. Only an amount has to be numeric.
    positions = numeric_columns(fields)
    positions.update(i for role, i in fields.items() if role.startswith("refund_")
                     and CURRENCY_AFFIX.sub("", key(header[i])) in _REFUND_AMOUNTS)
    return sorted(positions)


class DateMeasure(Stop):
    """An Excel date/time in a numeric field. Never return source values."""

    def __init__(self, index, row, column):
        super().__init__("date_measure")
        self.sheet = index + 1
        prefix, suffix = divmod(column, 26)
        self.cell = (chr(64 + prefix) if prefix else "") + chr(65 + suffix) + str(row)


def validate_measures(positions, index, number, row):
    for pos in positions:
        if pos < len(row) and isinstance(row[pos], ExcelDate):
            raise DateMeasure(index, number, pos)


class Cube:
    def __init__(self):
        self.data = {}
        self.buckets = 0
        self.lines = {}

    def sale_line(self, dim, label, sale, loss, net, units):
        # Every invoice line contributes to the same five cells. Resolve the
        # bucket once and keep the original input order and Decimal precision.
        cells = self.lines.get((dim, label))
        if cells is None:
            cells = []
            for metric in ("gross", "returns", "net", "return_pct", "units"):
                self.put(metric, dim, label, D(0), D(0) if metric == "return_pct" else None, count=0)
                cells.append(self.data[metric, dim][label])
            self.lines[dim, label] = cells
        for cell, value in zip(cells, (sale, loss, net, loss * 100, units)):
            cell[0] += value
            cell[2] += 1
        cells[3][1] += sale

    def put(self, measure, dimension, label, value, weight=None, *, count=1):
        groups = self.data.setdefault((measure, dimension), {})
        if label not in groups:
            self.buckets += 1
            check(self.buckets <= 250000 and len(label) <= 160, "groups")
            groups[label] = [D(0), None, 0]
        cell = groups[label]
        cell[0] += value
        if weight is not None:
            cell[1] = (cell[1] or 0) + weight
        cell[2] += count

    def rows(self, *, item_tail=None):
        out = []
        for (measure, dimension), groups in self.data.items():

            render = (
                quantity
                if measure in ("units", "observed_units", "modeled_units", "residual")
                else display
            )
            weight = (
                quantity
                if measure in ("list_price", "real_price", "unit_cost", "unit_storage", "unit_inbound")
                else display
            )

            def point(label, c):
                v, denom, n = c
                y = v if denom is None else v / denom if denom else None
                return [
                    label,
                    (
                        str(y.quantize(D(".0001"), rounding=ROUND_HALF_UP))
                        if measure == "util" and y is not None
                        else render(y)
                    ),
                    n,
                    render(v),
                    weight(denom),
                ]

            data = [point(k, c) for k, c in groups.items()]
            if dimension == "band":
                data.sort(key=lambda r: int(r[0]) if r[0].isdigit() else 101)
            elif dimension in ("month", "quarter", "year", "future"):
                data.sort()
                check(len(data) <= 240, "groups")
            else:
                data.sort(key=lambda r: (r[1] is None, D(r[1] or 0).copy_negate(), r[0]))
            total = sum(c[0] for c in groups.values())
            ratio = next(iter(groups.values()))[1] is not None
            denom = sum(c[1] for c in groups.values()) if ratio else None
            count = len(data)
            if dimension in (
                "origin",
                "destination",
                "lane",
                "route",
                "season_market",
                "age_segment",
                "age_payment",
                "service_carrier",
                "service_zone",
                "carrier",
                "bridge",
            ):
                check(count <= 500, "groups")
            elif count > 40 and dimension not in ("month", "year", "quarter"):
                # Preserve the ordinary top-ten display contract, including ties.
                # Keep its complement privately so comparisons can rank *every*
                # item, in either direction, even across disjoint metric leaders.
                if dimension == "item" and count > INLINE_ITEMS:
                    shown = PREVIEW_ROWS
                else:
                    shown = next((i for i in range(10, count) if data[i][1] != data[9][1]), count)
                    check(shown <= 200, "groups")
                if item_tail is not None and dimension == "item" and shown < count:
                    item_tail[measure] = data[shown:]
                if dimension != "item" or count <= INLINE_ITEMS:
                    data = data[:shown]
            out.append(
                bound_panel(dict(
                    metric=measure,
                    by=dimension,
                    rows=data,
                    groups=count,
                    value=render(total / denom if denom else None if ratio else total),
                ), presorted=True)
            )
        return out


def backtest(days):
    """Forward-only, fixed-origin blocks. Do not impute missing calendar days."""
    start, end = min(days), max(days)
    if (end - start).days < 139:
        return [], []

    def estimate(cut, i):
        offsets = [[1], range(1, 8), [7 - i % 7], range(7 - i % 7, 57 - i % 7, 7)]
        result = []
        for seq in offsets:
            obs = [days[cut - timedelta(days=n)] for n in seq if cut - timedelta(days=n) in days]
            if not obs:
                return []
            result.append([sum(t) / len(t) for t in zip(*obs)])
        return result

    metrics = ("gross", "returns", "net")
    labels = ("last", "mean7", "week", "weekday8")
    scores = Cube()
    for fold in range(3):
        cut = end - timedelta(days=83 - 28 * fold)
        for i in range(28):
            d = cut + timedelta(days=i)
            if d not in days:
                continue
            for label, pred in zip(labels, estimate(cut, i)):
                for name, actual, expected in zip(metrics, days[d], pred):
                    scores.put("mae_" + name, "method", label, abs(actual - expected), 1)
                    scores.put(
                        "wape_" + name, "method", label, 100 * abs(actual - expected), abs(actual)
                    )
    estimates = Cube()
    cut = end + timedelta(days=1)
    for i in range(28):
        for label, pred in zip(labels, estimate(cut, i)):
            for name, expected in zip(metrics, pred):
                estimates.put("estimate_" + name, "method", label, expected)
    # Model only days with comparable observations. Never impute missing days as zero.
    for offset in range(24):
        year, m = divmod(end.year * 12 + end.month + offset, 12)
        for n in range(1, calendar.monthrange(year, m + 1)[1] + 1):
            when = date(year, m + 1, n)
            points = estimate(cut, (when - cut).days)
            if points:
                for method, values in zip(labels, points):
                    for metric, expected in zip(metrics, values):
                        prefix = "scenario_" if method == "weekday8" else "scenario_" + method + "_"
                        estimates.put(prefix + metric, "future", when.isoformat()[:7], expected)
    return scores.rows(), estimates.rows()


class Analysis:
    def __init__(self):
        self.cube = Cube()
        self.cells = {}
        self.series = Series()
        self.recent = Recent()
        self.facets = Facets(self.cube)
        self.initialize()

    def observe(self, labels, **metrics):
        if "month" not in labels:
            return
        key = labels["month"], labels.get("group", "")
        values, count = self.cells.get(key, ({}, 0))
        check(not values or values.keys() == metrics.keys(), "ambiguous")
        for name, amount in metrics.items():
            values[name] = values.get(name, D(0)) + amount
        self.cells[key] = values, count + 1
        check(len(self.cells) <= 40000, "groups")

    def initialize(self):
        self.issues = Counter()
        self.sources = []
        self.days = defaultdict(lambda: [D(0), D(0), D(0)])
        self.people = defaultdict(set)
        self.active = defaultdict(set)
        self.orders = OrderIndex()
        self.parse_number = lru_cache(maxsize=8192)(number)
        self.partitionable = True
        self.entities = {}
        self.edges = []
        self.daily_keys = {}
        self.fee_orders = set()
        self.record_ids = set()
        self.incomplete_costs = set()
        self.lineage = {}
        self.client_balance = defaultdict(lambda: [D(0), D(0)])
        self.count = 0

    def link(self, kind, identifier, item, group, parent=None):
        check(identifier and (kind, identifier) not in self.entities, "duplicate")
        self.entities[kind, identifier] = (item, group)
        if parent:
            self.edges.append((parent, item, group))

    def consume(self, r):
        self.count += 1
        check(self.count <= MAX_ROWS, "limit")
        cache = {}

        def num(field):
            if field not in cache:
                cache[field] = self.parse_number(r[field])
            return cache[field]

        def put(metric, dim, val, denom=None):
            if dim in labels:
                self.cube.put(metric, dim, labels[dim], val, denom)

        labels = {
            k: r[k] or "∅" for k in ("group", "item", "category", "segment", "mode", "carrier") if k in r
        }
        item, group = r.get("item"), r.get("group")
        if "date" in r:
            d = day(r["date"])
            month = labels["month"] = d.isoformat()[:7]
            labels["year"] = str(d.year)
            labels["quarter"] = f"{d.year} Q{(d.month-1)//3+1}"
        if "list" in r or "audience" in r:
            check("date" in r and item, "schema")
        self.facets.observe(r, num, labels)
        if "storage" in r:
            parts = [num(k) for k in r if k.startswith("expense")]
            if parts and abs(sum(parts) - num("storage")) > D(".01"):
                self.issues["cost_gap"] += 1
            for index, amount in enumerate(parts, 1):
                for dim in ("quarter", "group"):
                    put("part_" + str(index), dim, amount)
        if "dispatch" in r:
            self.lineage["dispatch", r["dispatch"]] = (r["stock"], num("delivery"))
            self.link("dispatch", r["dispatch"], item, group, ("stock", r["stock"]))
        elif "stock" in r:
            self.lineage["stock", r["stock"]] = (r["shipment"], num("storage"))
            self.link("stock", r["stock"], item, group, ("shipment", r["shipment"]))
        elif "shipment" in r:
            self.lineage["shipment", r["shipment"]] = (r["mode"], num("inbound"))
            self.link("shipment", r["shipment"], item, group, ("item", item))
        elif "declared" in r and item:
            self.link("item", item, item, None)
            return

        for cost, dims in (
            ("delivery", ("carrier", "month")),
            ("inbound", ("mode",)),
            ("storage", ("quarter", "group")),
        ):
            if cost not in r:
                continue
            amount = num(cost)
            # A stated rate is a cross-check, never an additive cost or a weight.
            if "reported_unit_cost" in r:
                units, rate = num("units"), num("reported_unit_cost")
                if units <= 0 or abs(rate * units - amount) > D(".005") * units:
                    self.issues["unit_cost_gap"] += 1
            if cost == "storage":
                self.series.add("market_quarter", group, labels.get("quarter"), cost, amount)
            for dim in dims:
                put(cost, dim, amount)
                put("mean_" + cost, dim, amount, 1)
                if "units" in r:
                    put("unit_" + cost, dim, amount, num("units"))
                if cost == "inbound" and "delay" in r:
                    put("late_pct", dim, 100 * int(num("delay") > 0), 1)
                if "surcharge" in r:
                    put("surcharge", dim, num("surcharge"))
                    put("surcharge_pct", dim, 100 * num("surcharge"), amount)
                if "duty" in r:
                    put("duty_pct", dim, 100 * num("duty"), amount)
                    put("duty", dim, num("duty"))
                for field in ("delay", "turnover", "duration", "score"):
                    if field in r:
                        put(field, dim, num(field), 1)
                if "ontime" in r:
                    check(num("ontime") in (0, 1), "number")
                    put("on_time_pct", dim, 100 * num("ontime"), 1)
            return

        if "audience" in r:
            expected = math.prod(num(k) for k in ("audience", "conversion", "frequency", "basket"))
            if abs(expected - num("units")) > D(".5"):
                self.issues["volume_gap"] += 1
            for dim in ("month", "item"):
                put("modeled_units", dim, expected)
                put("observed_units", dim, num("units"))
                put("residual", dim, num("units") - expected)
                for name in ("audience", "conversion", "frequency", "basket"):
                    put("driver_" + name, dim, num(name), 1)
            self.track("driver", (d, item), num("units"))
            return
        if "list" in r:
            q, p = num("units"), num("list")
            discounts = [num(k) for k in r if k.startswith("discount")]
            check(all(0 <= x <= 1 for x in discounts), "number")
            price = p * math.prod(1 - x for x in discounts)
            if "record_id" in r:
                check(r["record_id"] and r["record_id"] not in self.record_ids, "record_grain")
                self.record_ids.add(r["record_id"])
            if "expense_order" in r and "order" in r:
                # No allocation rule exists for a charge spanning several rows.
                order = fee_order_key(r["order"])
                check(order and order not in self.fee_orders, "order_grain")
                self.fee_orders.add(order)
            if any(k.startswith("refund_") for k in r):
                self.issues["refund_basis"] += 1
            self.track("sale", (d, item), q)
            revenue = price * q
            self.series.add("item", item, month, "sales", revenue)
            fields = [k for k in r if k.startswith("expense")]
            if "expense_order_pending" in r or "expense_unallocated" in r:
                issue = "order_fee_basis" if "expense_order_pending" in r else "order_grain"
                self.issues[issue] += 1
                fields = []
            elif any(k.startswith("expense_pending_") for k in fields):
                self.issues["charge_basis"] += 1
                fields = []
            elif fields == ["expense_order"] or any(not r[k] for k in fields):
                # An order fee alone cannot establish the cost of the goods.
                if not self.incomplete_costs:
                    # A cross-filter must never see partial profit as a full
                    # month/region total, irrespective of input order.
                    for values, _ in self.cells.values():
                        values.pop("profit", None)
                self.incomplete_costs.add(item)
                self.issues["incomplete_cost"] += 1
                fields = []
            expenses = [num(k) if k in _LINE_AMOUNTS else num(k) * q for k in fields]
            if expenses:
                cost = sum(expenses)
                profit = revenue - cost
                annual = self.facets.annual[item]
                n, sales, outlay = annual.get(month, (0, 0, 0))
                annual[month] = (n + q, sales + revenue, outlay + cost)
                self.series.add("item", item, month, "profit", profit)
            self.recent.add(d, item, revenue, q, profit if expenses else None)
            self.observe(labels, sales=revenue,
                         **({"profit": profit} if expenses and not self.incomplete_costs else {}))
            for dim in ("month", "year", "item"):
                put("sales", dim, revenue)
                put("units", dim, q)
                put("list_price", dim, p * q, q)
                put("real_price", dim, revenue, q)
                put("discount_pct", dim, 100 * (p - price) * q, p * q)
                if expenses:
                    put("cost", dim, cost)
                    put("unit_cost", dim, cost, q)
                    put("profit", dim, profit)
                    put("margin_pct", dim, profit * 100, revenue)
                    for i, value in enumerate(expenses, 1):
                        put("expense_" + str(i), dim, value)
            return
        if "amount" in r:
            x = num("amount")
            if "date" in r and "item" in r:
                self.recent.add(d, item, x, num("units") if "units" in r else None)
            self.observe(labels, sales=x)
            self.series.add("segment", r.get("segment"), labels.get("month"), "sales", x)
            self.series.add("mix", group, r.get("category"), "sales", x)
            for dim in ("month", "segment", "item", "group", "category"):
                put("sales", dim, x)
                put("mean_row", dim, x, 1)
                if "units" in r:
                    put("units", dim, num("units"))
                if "score" in r:
                    put("score", dim, num("score"), 1)
                if "price" in r and "units" in r:
                    put("list_price", dim, num("price") * num("units"), num("units"))
            if "price" in r and "units" in r and abs(num("price") * num("units") - x) > D(".01"):
                self.issues["price_gap"] += 1
            if "segment" in r and r.get("client"):
                self.people[labels["segment"]].add(r["client"])
            return
        if "units" in r and "price" in r and "date" in r:
            q = num("units")
            x = q * num("price")
            sale, loss = max(x, 0), max(-x, 0)
            self.observe(labels, gross=sale, returns=loss, net=x)
            self.series.add("item", item, month, "net", x)
            for i, value in enumerate((sale, loss, x)):
                self.days[d][i] += value
            # Positive purchases only. Reversals do not count as sales.
            units = q if q > 0 and sale else D(0)
            for dim in ("month", "group", "item"):
                if dim in labels:
                    self.cube.sale_line(dim, labels[dim], sale, loss, x, units)
            if r.get("client"):
                balance = self.client_balance[r["client"]]
                balance[0] += sale
                balance[1] += loss
                if sale:
                    self.active[month].add(r["client"])
            if r.get("order") and r["order"].casefold().startswith("c") != (q < 0):
                self.issues["sign_check"] += 1
            if not r.get("client"):
                self.issues["anonymous"] += 1
            if sale and not r.get("order"):
                self.partitionable = False
            if sale and "order" in r and (not r["order"] or ("client" in r and not r["client"])):
                self.issues["unkeyed_sale"] += 1
            elif sale and r.get("order"):
                if not self.orders.add(r["order"], r.get("client"), group, sale, q):
                    self.partitionable = False
            return
        raise Stop("schema")

    def track(self, kind, key, value):
        table = self.daily_keys.setdefault(kind, {})
        check(key not in table, "duplicate")
        table[key] = value

    def _withhold_partial_costs(self):
        """Keep only complete SKU evidence, never partial totals or comparisons."""
        for key, groups in list(self.cube.data.items()):
            metric, dim = key
            if metric not in {"profit", "cost", "unit_cost", "margin_pct"} and not metric.startswith("expense_"):
                continue
            if dim == "item":
                for item in self.incomplete_costs:
                    groups.pop(item, None)
            if dim != "item" or not groups:
                del self.cube.data[key]
        for item in self.incomplete_costs:
            self.facets.annual.pop(item, None)
        for key in list(self.series.points):
            dim, metric, item, _ = key
            if dim == "item" and metric == "profit" and item in self.incomplete_costs:
                del self.series.points[key]
                self.series.totals[dim, metric].pop(item, None)

    def finish(self):
        for parent, item, group in self.edges:
            if parent not in self.entities:
                self.issues["orphan"] += 1
                continue
            p, region = self.entities[parent]
            if p != item or (region and region != group):
                self.issues["mismatch"] += 1
        # Attribute each child exactly once. Never repeat a parent's cost per child.
        if self.edges and not self.issues["orphan"] and not self.issues["mismatch"]:
            for (kind, _), (parent, amount) in self.lineage.items():
                if kind == "dispatch":
                    parent = self.lineage["stock", parent][0]
                mode = parent if kind == "shipment" else self.lineage["shipment", parent][0]
                self.cube.put("linked_" + kind, "mode", mode, amount)
        if len(self.daily_keys) == 2:
            check(self.daily_keys["sale"] == self.daily_keys["driver"], "mismatch")
        sales = self.daily_keys.get("sale", {})
        # Uniqueness of (day, item) makes this an exact coverage test without
        # allocating the dense date × item grid or relying on equal row counts.
        aligned = bool(sales) and len(sales) == len({d for d, _ in sales}) * len({i for _, i in sales})
        if self.incomplete_costs:
            self._withhold_partial_costs()
        conflicts = self.orders.conflicts()
        if conflicts:
            self.issues["order_conflict"] += conflicts
        self.facets.finish(self.client_balance, self.orders.frequency)
        for name, members in self.people.items():
            self.cube.put("people", "segment", name, len(members))
        known = set()
        for m, members in sorted(self.active.items()):
            self.cube.put("active", "month", m, len(members))
            self.cube.put("new", "month", m, len(members - known))
            self.cube.put("repeat", "month", m, len(members & known))
            known.update(members)
        for paid, returned in self.client_balance.values():
            if paid:
                self.cube.put("buyer_pct", "population", "buyers", 100 * returned / paid, 1)
            else:
                self.issues["zero_base"] += 1
            self.cube.put("pooled_pct", "population", "identified", 100 * returned, paid)
        # Keep sufficient statistics only. IDs never leave the import worker.
        buckets = {}
        for amount, units, group in self.orders.values():
            band = next((str(v) for v in (1, 5, 10, 25, 50, 100) if units <= v), ">100")
            self.cube.put("orders", "band", band, 1)
            self.cube.put("basket", "band", band, amount, 1)
            if self.partitionable:
                part = buckets.setdefault(group, {}).setdefault(band, [D(0), 0])
                part[0] += amount
                part[1] += 1
                if len(buckets) > 4096:
                    self.partitionable = False
        scores, forecasts = backtest(self.days) if self.days else ([], [])
        for (measure, dim), groups in list(self.cube.data.items()):
            if measure in ("sales", "net") and dim in ("group", "category", "segment"):
                total = sum(x[0] for x in groups.values())
                if total > 0:
                    for group, (v, _, _) in groups.items():
                        self.cube.put("share_pct", dim, group, 100 * v, total)
        item_tail = {}
        panels = self.cube.rows(item_tail=item_tail) + scores + forecasts
        check(panels, "schema")
        if self.incomplete_costs:
            for panel in panels:
                metric = panel["metric"]
                if metric in {"profit", "cost", "unit_cost", "margin_pct"} or metric.startswith("expense_"):
                    panel["value"] = None
        return dict(
            order_groups=(
                {g: {k:[str(v),n] for k,(v,n) in bands.items()} for g,bands in buckets.items()}
                if self.partitionable and not (self.issues.get("order_conflict") or self.issues.get("unkeyed_sale"))
                else None
            ),
            item_dates_aligned=aligned,
            recent=self.recent.finish(),
            sources=self.sources,
            item_tail=item_tail,
            issues=self.issues,
            rows=self.count,
            links=len(self.edges)
            + len(self.daily_keys.get("driver", {})) * (len(self.daily_keys) == 2),
            cells=[
                [m, g, {k: str(v) for k, v in metrics.items()}, n]
                for (m, g), (metrics, n) in self.cells.items()
            ],
            series=list(self.series.panels(display)),
            panels=panels,
        )


def table_family(columns):
    keys = ("delivery", "storage", "inbound", "list", "amount", "audience", "declared")
    return next((key for key in keys if key in columns), "lines")


class Workbook:
    """Incremental aggregation so a verified input stream need not be opened twice."""

    def __init__(self):
        self.analysis = Analysis()
        self.seen, self.units = set(), set()

    def add(self, index, encoding, rows, *, prepared, withhold_order_fees=False, progress=None):
        analysis, seen, units = self.analysis, self.seen, self.units
        columns = None
        start, cached, first, end = analysis.count, 0, None, None
        for n, row, formulas in rows:
            check(len(row) <= MAX_COLS, "limit")
            if not any(row):
                continue
            if columns is None:
                check(n <= 32, "schema")
                if sum(bool(v) for v in row) < 2:
                    continue
                columns, unit = schema(row)
                if withhold_order_fees and "expense_order" in columns:
                    # Carry this restriction in the source mapping. A follow-up
                    # filter could otherwise hide the other rows of the order.
                    columns["expense_unallocated"] = columns.pop("expense_order")
                check(len(columns) >= 2 and not formulas, "schema")
                if unit != "¤":
                    units.add(unit)
                check(len(units) <= 1, "currency")
                width, header = len(row), n
                measures = measure_positions(columns, row) if encoding == "xlsx" else ()
                signature = table_family(columns)
                if prepared and signature in ("list", "lines", "amount"):
                    # Distinct sale representations can describe the same events.
                    signature = "sales"
                check(signature not in seen, "ambiguous")
                seen.add(signature)
                continue
            check(len(row) <= width or not any(row[width:]), "schema")
            if measures:
                validate_measures(measures, index, n, row)
            row.extend([""] * max(0, width - len(row)))
            r = {role: row[i].strip() for role, i in columns.items()}
            check(all(len(x) <= MAX_COLS * 64 for x in r.values()), "limit")
            if formulas:
                cached += len(set(columns.values()) & formulas)
            first, end = first or n, n
            try:
                analysis.consume(r)
                if progress and analysis.count % 5000 == 0:
                    progress("scan", analysis.count)
            except KeyError:
                raise Stop("schema") from None
        check(columns and analysis.count > start, "schema")
        if cached:
            analysis.issues["cached"] += cached
        analysis.sources.append(
            dict(
                index=index,
                rows=analysis.count - start,
                header=header,
                start=first,
                end=end,
                encoding=encoding,
                fields=columns,
            )
        )

    def finish(self, progress):
        progress("summarize", self.analysis.count)
        return dict(self.analysis.finish(), currency=next(iter(self.units), "¤"))


def analyze(path, indexes, progress, *, row_filter=None, withhold_order_fees=False):
    book = Workbook()
    for index, encoding, rows in tables(path, indexes, progress, preserve=row_filter is not None):
        if row_filter is not None:
            rows = row_filter(rows, index)
        book.add(index, encoding, rows, prepared=row_filter is not None,
                 withhold_order_fees=withhold_order_fees, progress=progress)
    return book.finish(progress)
