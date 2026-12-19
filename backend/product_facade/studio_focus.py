"""D1 bounded intent, focus and exact arithmetic. Never execute user text."""

from decimal import Decimal, ROUND_HALF_UP, localcontext
import re
from unicodedata import normalize


class Clarify(Exception):
    pass


def resolve(question, source, focus=None):
    text = normalize("NFKC", question).casefold().strip()
    months, regions = source["months"], source["regions"]
    current = focus or dict(m=len(months)-1, r=-1, kind="trend")
    m, r, kind = current["m"], current["r"], current["kind"]
    if not text or re.search(
        r"利润|成本|销量|客|退货|库存|订单|预测|同比|今年|去年|明年|上年|季度|转化|产品|天气|不要|排除|不含|"
        r"profit|cost|unit|order|customer|inventory|forecast|year|yoy|quarter|exclude|except|refund|margin", text
    ):
        raise Clarify("scope")

    # Parse literal labels first. A missing region must not default to all regions.
    hits = []
    for i in sorted(range(len(regions)), key=lambda i: -len(regions[i])):
        label = normalize("NFKC", regions[i]).casefold()
        pattern = re.escape(label)
        if label.isascii():
            pattern = r"(?<![a-z0-9])" + pattern + r"(?![a-z0-9])"
        text, count = re.subn(pattern, " ", text)
        if count:
            hits.append(i)
    if len(hits) > 1:
        raise Clarify("scope")
    if hits:
        r = hits[0]
    elif re.search("全部|合计|总体|整体|总额|总销售|各地|各区|所有|哪|其他|all|overall|total|which", text):
        r = -1

    numerals = "一 二 三 四 五 六 七 八 九 十 十一 十二".split()
    text = re.sub("([一二三四五六七八九十]{1,3})月",
                  lambda x: str(numerals.index(x[1])+1 if x[1] in numerals else 99)+"月", text)
    dates = re.findall(r"(?:(\d{4})[-年/](\d{1,2})月?|(\d{1,2})月)", text)
    prev = re.search("上个?月|前一个月|previous month|last month", text)
    after = re.search("下个?月|next month", text)
    if len(dates) + bool(prev) + bool(after) > 1:
        raise Clarify("time")
    if dates:
        year, mo, bare = dates[0]
        choices = [i for i, d in enumerate(months)
                   if (not year or d[:4] == year) and int(d[-2:]) == int(mo or bare)]
        if len(choices) != 1:
            raise Clarify("time")
        m = choices[0]
    m += bool(after) - bool(prev)
    if not 0 <= m < len(months):
        raise Clarify("time")
    text = re.sub(r"\d{4}[-年/]\d{1,2}月?|\d{1,2}月", " ", text)
    if re.search(r"\d|[<>=%]", text):
        raise Clarify("scope")

    modes = (
        ("versions", "版本|两版|修订|两份|version|revision"),
        ("heat", "热力|热图|heat"),
        ("rank", "排名|排行|排序|rank"),
        ("regions", "地区|各区|区域|构成|占比|贡献|拖累|为什么|原因|region|share|contribution|drag|why|breakdown"),
        ("trend", "反例|季节|异常|counterexample|seasonal|anomal|趋势|环比|增长|下降|变化|异常|探索|最高|最低|trend|change|explore|unusual|peak|lowest|highest"),
    )
    mode = next((k for k, pattern in modes if re.search(pattern, text)), None)
    if not (mode or dates or hits or prev or after or re.search(
        "销售|收入|营收|公式|核实|怎么算|计算|继续|建议|调查|sales|revenue|formula|calculate|investigate|check|next step", text
    )):
        raise Clarify("scope")
    # Unconsumed filters, metrics and comparisons cannot be silently dropped.
    words = (
        "sales revenue monthly by month months all region regions regional contribution contributions to the and "
        "what this is was are how did show me compare two versions version revisions revision explore changes "
        "change unusual investigate next steps step check formula calculate calculated why share shares "
        "total overall dragged down which breakdown growth heatmap heat map ranking rank trend trends "
        "peak lowest highest previous last vs of in for please distribution chart "
        "full period anomaly anomalies counterexamples counterexample seasonal seasonality patterns pattern look evidence"
    ).split()
    rest = re.sub(r"[a-z]+", lambda m: "" if m[0] in words else m[0], text)
    rest = re.sub(
        "各地区|哪个地区|地区|区域|各区|各地|哪个区|上个月|下个月|前一个月|上月|下月|销售额?|营收|收入|环比|"
        "热力图?|热图|排名|排行|排序|版本|两版|修订|两份|构成|占比|贡献|拖累|为什么|原因|"
        "是否|全期|反例|季节性|季节|排查|证据|趋势|增长|下降|变化|异常|探索|最高|最低|最大|月份|月度|继续|建议|调查|核实|怎么算|计算|公式|"
        "两个|对比|比较|整体|合计|总额|总体|全部|所有|其他|哪个|哪些|一下|看看|查看|分析|找出|值得关注|自主|生成|"
        "怎么样|怎么|多少|什么|情况|显示|请|我|帮|给|想|看|各|按|总|的|了|呢|吗|是|和|与|对|有|图|[\\s?!.,、。]", "", rest)
    if rest.strip():
        raise Clarify("scope")
    screen = re.search("异常|反例|季节|counterexample|seasonal|anomal|unusual", text)
    if screen and (mode != "trend" or current["kind"] == "versions"):
        raise Clarify("scope")
    kind = mode or kind
    if kind in {"rank", "heat", "regions"} and not regions:
        raise Clarify("region")
    if kind == "rank":
        r = -1
    topic = "facts"
    if re.search("继续|建议|核实|调查|为什么|原因|why|check|investigate|next step", text):
        topic = "investigate"
    elif re.search("怎么算|计算|公式|formula|calculat", text):
        topic = "formula"
    if re.search("反例|季节|counterexample|seasonal", text):
        topic = "counter"
    return dict(m=m, r=r, kind=kind, topic=topic)


def ratio(x, y):
    if y is None or y <= 0:
        return None
    with localcontext() as ctx:
        ctx.prec = 60
        return str((Decimal(x)*100/y).quantize(Decimal(".01"), rounding=ROUND_HALF_UP))


def facts(sources, focus):
    """All returned amounts are decimal strings of minor units, including negatives."""
    s = sources[0]
    m, r = focus["m"], focus["r"]

    def series(source):
        return [int(v) for v in source["totals"]] if r < 0 else [
            int(row[r]) for row in source["values"]]

    ys = series(s)
    x, prev = ys[m], ys[m-1] if m else None
    out = dict(amount=str(x), before=None, delta=None, rate=None)
    if focus["kind"] == "versions":
        old, new = sorted(sources, key=lambda a: a["version"])
        a, b = series(old), series(new)
        x, prev = b[m], a[m]
        out.update(amount=str(x), changed=[i for i in range(len(a)) if a[i] != b[i]])
    if prev is not None:
        out.update(before=str(prev), delta=str(x-prev), rate=ratio(x-prev, prev))
    return out
