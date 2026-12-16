"""Trusted answer surface. Never take external prose or a client-supplied finding."""
from decimal import Decimal, localcontext
from fractions import Fraction

from .core import Stop, need
from .investigation import investigate


ASK = {
    "goal": "这次要优先查看哪个事件？请指定一项。",
    "definition": "要看发生次数，还是某个群体中发生的比例？",
    "population": "计算比例时，应把哪个群体作为分母？",
    "time": "要比较上个完整月与前一个月，还是与去年同月？",
    "incomplete": "本期尚未结束。可以改用上个完整月比较吗？",
    "missing_period": "缺少对应月份的数据。可以补齐数据或改换比较期吗？",
    "zero_base": "比较期内有一个月分母为零。要换一个时间窗口吗？",
    "group_base": "有分组的分母为零。可以核对分组范围吗？",
    "group_coverage": "当前分组无法完整比较。可以调整分组粒度吗？",
}


def percent(value, unit="%"):
    exact = Fraction(value)*100
    with localcontext() as ctx:
        ctx.prec = 32
        rounded = f"{Decimal(exact.numerator)/Decimal(exact.denominator):.4f}".rstrip("0").rstrip(".")
    if exact and not Decimal(rounded):
        return ("小于" if exact > 0 else "大于负") + "0.0001" + unit
    return ("约" if Fraction(rounded) != exact else "") + rounded + unit


def answer(question, catalog, terms, as_of, source, *, policy="segment"):
    try:
        scope = source.identity()
        result = investigate(question, catalog, terms, as_of, source, policy=policy)
        need(source.identity() == scope, "authorization_changed")
        if result["status"] == "clarify":
            reason = result["reason"]
            options = []
            if reason == "population":
                options = sorted({terms[b][0] for a,b in catalog.ratios
                                  if any(t in question for t in terms[a])})
            return dict(**result, question=ASK.get(reason, "请核对数据范围和比较条件。"),
                        options=options)
        if result["status"] != "verified":
            return result
        fact, finding = result["measure"], result["finding"]
        rate = fact["unit"] == "share"
        label = terms[fact["fields"][0]][0]
        if rate:
            label += "占" + terms[fact["fields"][1]][0] + "的比例"
        else:
            label += "次数"
        value = percent if rate else str
        diff = Fraction(fact["delta"])
        delta = percent(abs(diff),"个百分点") if rate else str(abs(diff))+"次"
        action = "持平" if not diff else ("上升" if diff > 0 else "下降") + delta
        old,new = (p[:7] for p in result["periods"])
        line = f"{label}，{old} 为{value(fact['before'])}，{new} 为{value(fact['after'])}，{action}。"
        lines = [dict(text=line, sources=fact["citations"])]
        if finding:
            if finding["kind"] == "segment":
                fall = -Fraction(finding["delta"])
                magnitude = percent(fall,"个百分点") if rate else str(fall)+"次"
                text = f"分组 {finding['group']} 降幅最大，下降{magnitude}。建议核对该组的记录覆盖范围。"
            else:
                within = percent(finding["within"],"个百分点")
                shift = percent(finding["shift"],"个百分点")
                text = ("各组均上升，但汇总下降。" if finding["reversal"] else "")
                text += f"按上期权重计算，组内变化为{within}，权重变化项为{shift}。建议复核各组分母占比。"
            lines.append(dict(text=text+"这只能描述变化，无法判断原因。",
                              sources=finding["citations"]))
        need(source.identity() == scope, "authorization_changed")
        return dict(**result, lines=lines)
    except Stop as exc:
        return dict(status=exc.level, reason=exc.code)
