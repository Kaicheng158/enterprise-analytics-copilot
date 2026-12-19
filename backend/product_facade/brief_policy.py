"""Bounded language and evidence rules for monthly sales totals. No model or SQL."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext
import re
from unicodedata import normalize


class Reject(Exception):
    """A safe refusal before any execution is created."""


MESSAGES = {
    "metric": "只能核对销售额。当前没有支持所问指标的证据。",
    "scope": "仅支持全部地区的月度销售额环比。请去掉其他口径，或取消本次调查。",
    "missing_month": "缺少连续月份或部分地区记录，请补全后上传新修订。",
    "grain": "需要每月月初标记、每地区每月一行的完整月汇总，不能包含当月或未来月份。",
    "schema": "请确认唯一的日期列和带币种的销售额列。地区列可选，不支持混合口径。",
    "amount": "金额缺失或精度超出支持范围，请检查修订。",
}
METRIC = re.compile(
    "销售收入|销售金额|销售总额|销售额|营收额?|营业收入|revenue|sales|销售(?=有|的|趋势|异常|$)"
)
WHOLE = re.compile(
    "这?两年|近两年|过去两年|2年|24个?月|全部月份|全期|所有月份|整个期间|趋势|经营异常|异常"
)
RECENT = re.compile("(?:(?:最近|最新|最后)(?:一|两|1|2)?个?(?:完整)?月份?|末月|环比)")
FILL = re.compile(
    "请问|请|帮我|给我|麻烦|看一下|看看|查看|核对|比较|对比|分析|调查|计算|"
    "这份数据|文件|数据|前一个月|较前月|比前月|与前月|前月|多少|怎样|怎么样|如何|"
    "变化率?|增长率?|涨跌|增减|下降|差额|增幅|变动|情况|表现|有什么问题|有什么|"
    "为|的|了|和|与|跟|比|有|吗|呢|吧|是|到底|[?,。!、;]"
)


def english_intent(text):
    """Consume the whole request. A date filter or unexplained qualifier must not vanish."""
    if not re.search(r"\b(?:sales|revenue)\b", text) or re.search(
        r"\b(?:profit|costs?|margin|orders?|units|volume|tax)\b", text
    ):
        raise Reject("metric")
    action = r"(?:(?:please )?(?:show(?: me)?|compare|check|what is|what was|how did) )?"
    metric = r"(?:the )?(?:total )?(?:sales(?: revenue)?|revenue)"
    window = r"(?:(?:the )?(?:last|latest|most recent) (?:two|2) (?:complete |full )?months)"
    mom = r"(?:month[ -]over[ -]month|mom)"
    change = r"(?:change|difference|growth|comparison)"
    direct = (
        rf"{metric}(?: {change})? (?:for |over |in )?{window}",
        rf"{metric}(?: {change})? {mom}(?: {change})?",
        rf"(?:the )?{mom} {metric}(?: {change})?",
        rf"(?:the )?latest monthly {metric} {change}",
        rf"{metric} (?:in )?(?:the )?latest (?:complete )?month (?:vs\.?|versus|compared to) (?:the )?previous month",
    )
    if any(re.fullmatch(action + pattern, text) for pattern in direct):
        return "direct"
    if re.fullmatch(
        action + rf"(?:monthly )?{metric}(?: trends?| changes?| anomalies)?"
        r"(?: (?:for|over|across|in) (?:all months|the full period|the entire file))?", text
    ):
        return "confirm"
    raise Reject("scope")


def intent(question):
    normalized = " ".join(normalize("NFKC", question).casefold().split()).rstrip("?.!")
    if normalized.isascii():
        return english_intent(normalized)
    text = re.sub(r"\s+", "", normalize("NFKC", question).casefold())
    if re.search("利润|毛利|成本|订单量|销量|客单价|退款", text):
        raise Reject("metric")
    # Reject unexplained terms, including negations, filters and other time windows.
    if re.search(
        "不看|只看|不要|排除|去掉|同比|平均|累计|均价|每单|各区|按地区|今年|去年|本月",
        text,
    ):
        raise Reject("scope")
    if not METRIC.search(text):
        raise Reject("metric")
    ambiguous = WHOLE.search(text) or not RECENT.search(text)
    rest = re.sub(r"这两年|过去两年|近两年|近2年|这2年", "", text)
    for pattern in (METRIC, WHOLE, RECENT, FILL):
        rest = pattern.sub("", rest)
    # A previous month is allowed only as the explicit reference of the latest.
    before = re.search("前月|前一个月", text)
    if rest or (
        before
        and not re.search(
            r"(?:最近|最新|最后|末月).*?(?:比|较|跟|与)$", text[: before.start()]
        )
    ):
        raise Reject("scope")
    return "confirm" if ambiguous else "direct"


@dataclass(frozen=True)
class Scope:
    period: str
    measure: str
    currency: str
    months: tuple
    totals: tuple
    rows: tuple


def resolve(dataset, today: date):
    if len(dataset.tables) != 1 or len(dataset.tables[0].rows) > 5000:
        raise Reject("schema")
    (table,) = dataset.tables

    def field(names, kind, optional=False):
        found = [i for i, c in enumerate(table.columns) if (c.role or c.name.casefold()) in names]
        if optional and not found:
            return None
        if len(found) != 1 or table.columns[found[0]].kind != kind:
            raise Reject("schema")
        return found[0]

    t = field({"date", "month", "月份"}, "date")
    m = field({"revenue", "sales", "销售额"}, "money")
    r = field({"region", "地区"}, "text", True)
    if len(table.columns) != (3 if r is not None else 2):
        raise Reject("schema")
    amounts, lines = {}, {}
    for row in table.rows:
        if not row[t].value or (r is not None and not row[r].value):
            raise Reject("grain")
        day = date.fromisoformat(row[t].value)
        group = row[r].value if r is not None else ""
        if (
            day.day != 1
            or day >= today.replace(day=1)
            or group in amounts.setdefault(day, {})
        ):
            raise Reject("grain")
        if not row[m].value:
            raise Reject("amount")
        value = Decimal(row[m].value)
        if (
            not value.is_finite()
            or value.as_tuple().exponent < -2
            or abs(value) >= 10**16
        ):
            raise Reject("amount")
        amounts[day][group] = value
        lines.setdefault(day, []).append(row[m].location.row)
    days = sorted(amounts)
    if (
        len(days) < 2
        or len(days) > 200
        or any(
            (b.year - a.year) * 12 + b.month - a.month != 1
            or amounts[a].keys() != amounts[b].keys()
            for a, b in zip(days, days[1:])
        )
    ):
        raise Reject("missing_month")
    return Scope(
        table.columns[t].name,
        table.columns[m].name,
        table.columns[m].unit,
        tuple(d.isoformat() for d in days),
        tuple(sum(amounts[d].values()) for d in days),
        tuple(tuple(lines[d]) for d in days[-2:]),
    )


def summary(scope):
    a, b = scope.totals[-2:]
    diff = b - a
    with localcontext() as ctx:
        ctx.prec = 60
        rate = (
            (diff * 100 / a).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
            if a > 0
            else None
        )
    return dict(
        months=[d[:7] for d in scope.months[-2:]],
        currency=scope.currency,
        amounts=[f"{v:.2f}" for v in (a, b)],
        delta=f"{diff:.2f}",
        direction="上升" if diff > 0 else "下降" if diff < 0 else "持平",
        rate=f"{rate}%" if rate is not None else "不适用",
        period_field=scope.period,
        measure=scope.measure,
        source_rows=scope.rows,
        coverage=len(scope.months),
    )
