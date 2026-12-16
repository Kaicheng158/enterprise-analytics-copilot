"""Follow-up language, exact relative change and bounded evidence checks."""
from fractions import Fraction
import re

from .answer import percent
from .core import need
from .intent import normalize
from .investigation import Investigation
from .mix import decomposition


UP = "上升|上涨|增长|提高|增加|涨|升|高|多"
DOWN = "下降|下滑|减少|降低|下跌|跌|降|低|少"
EITHER = re.compile(rf"(?:到底)?(?:是)?(?:{UP}|{DOWN})了?还是(?:{UP}|{DOWN})了?(?:呢|啊|呀)?$")
RELATIVE = re.compile(
    rf"(?:相对)?(?P<movement>{UP}|{DOWN}|变化|变动|变化幅度|增幅|降幅|增长率|变化率)"
    r"(?:了|为|是)?(?:百分之(?:多少|几)|多少(?:%|百分比)|几个百分比|多少)?$"
)
WHY = re.compile(r"(?:能否|能|请|帮我)?(?:解释|分析|查|看看|追查)?(?:一下)?"
                 r"(?:为什么|原因(?:是什么|呢)?|怎么回事|什么原因|为啥)"
                 rf"(?P<direction>{UP}|{DOWN})?了?(?:吗|呢)?$")
WINDOW = re.compile(r"(?:不对,?)?(?:那|时间|时间范围|比较期)?(?:改成|改为|换成|换成看|看看|看|换为|按)?"
                    r"(?:上个?月)?(环比|同比|去年同期|前一个月)(?:呢|算|看看)?$")
POPULATION = re.compile(r"(?:不对,?)?(?:把)?(?:分母(?:改成|改为|换成|换为|用|按)|"
                        r"(?:改用|改按|按|用))(.+?)(?:作为分母|做分母|作分母|为分母|来算|算|呢)?$")


def direction(word):
    if word and re.fullmatch(UP+"|增幅|增长率", word):
        return 1
    if word and re.fullmatch(DOWN+"|降幅", word):
        return -1
    return 0


def compact(question):
    need(type(question) is str and 0 < len(question.strip()) <= 400, "unsupported", "clarify")
    return normalize(question).rstrip("?。!.")


def language(text):
    """Translate a precise suffix into the existing directed-comparison grammar."""
    either = EITHER.search(text)
    if either:
        x,y = either[0].removeprefix("到底").removeprefix("是").split("还是")
        need(direction(x.rstrip("了")) * direction(y.rstrip("了呢啊呀")) == -1,
             "ambiguous", "clarify")
        return text[:either.start()]+"相差多少", False
    m = RELATIVE.search(text)
    if m and (any(c in m[0] for c in ("%", "百分", "相对", "幅", "率"))):
        op = {1:"高吗", -1:"低吗", 0:"相差多少"}[direction(m["movement"]) if m["movement"]!="增长率" else 0]
        return text[:m.start()]+op, True
    amount = re.search(r"(上涨|增长|涨|下跌|下滑|跌)(了?(?:多少|几)?(?:次|个百分点)?(?:吗)?)$",text)
    if amount and (amount[1] != "下滑" or amount[2]):
        word = "上升" if direction(amount[1])>0 else "下降"
        text = text[:amount.start()] + word + amount[2]
    return text, False


def continuation(text):
    if text in ("看看分组","哪个组变化最大","具体是哪一组","分组看看","能再查一下吗"):
        return "why",0
    if m := WHY.fullmatch(text):
        return "why", direction(m["direction"])
    if m := WINDOW.fullmatch(text):
        return "window", "同比" if m[1] in ("同比","去年同期") else "环比"
    if m := POPULATION.fullmatch(text):
        return "population",m[1]
    if text in ("那百分比呢","那相对变化呢","换成相对百分比","相对变化呢","换成百分比","相对变化是多少","相对变化百分之多少"):
        return "unit",True
    if text in ("那百分点呢","那相差几个百分点呢","换成百分点","相差多少个百分点","差几个百分点"):
        return "unit",False
    return None


def relative(report):
    """Undefined relative growth is not an undefined underlying measurement."""
    direct = report["lines"][0]
    c = direct["comparison"]
    measure = report["measure"]
    subject, reference = c["subject"], c["reference"]
    old, new = Fraction(measure["before"]), Fraction(measure["after"])
    value, base = (new,old) if subject == report["periods"][1] else (old,new)
    change = (value-base)/base if base else None
    c.update(unit="percent",difference=str(100*change) if base else None)
    if not base:
        c["matches"] = None
        word = "起点和终点均为零，持平" if not value else "由零上升"
        text = f"{subject[:7]} 相比 {reference[:7]} {word}。参照值为零，无法计算相对百分比。"
    else:
        verdict = {True:"是的，", False:"不是，", None:""}[c["matches"]]
        label = "上升" if change>0 else "下降" if change<0 else "持平，变化为"
        text = f"{verdict}{subject[:7]} 相比 {reference[:7]} 相对{label}{percent(abs(change))}。"
    if c["matches"] is None and base and not change:
        text = f"{subject[:7]} 与 {reference[:7]} 持平，相对变化为0%。"
    direct["text"] = text


def gain(source, catalog, saved):
    """Reuse aggregate totals only for the same immutable authorized context."""
    report = saved.report
    fields = report["measure"]["fields"]
    check = Investigation(source,catalog,report["periods"],saved.scope)
    check.receipts.update(report["measure"]["citations"])
    for field in fields:
        check.totals[field] = saved.totals[field]
    groups,ref = check.read(fields[0], True)
    refs = [ref]
    shifts = {k:v-u for k,(u,v) in groups.items()}
    rate = len(fields)==2
    if rate:
        pop,ref = check.read(fields[1], True)
        refs.append(ref)
        need(set(pop)==set(groups), "group_alignment")
        need(all(x>0 for pair in pop.values() for x in pair), "group_base","clarify")
        need(all(v<=n for k in groups for v,n in zip(groups[k],pop[k])), "invalid_rate")
        shifts = {k:v/pop[k][1]-u/pop[k][0] for k,(u,v) in groups.items()}
        if max(shifts.values()) <= 0:
            need(catalog.allow_mix, "mix_scope")
            _, d = decomposition(groups,pop)
            detail = dict(kind="composition",within=d["within"],shift=d["composition"],
                          reversal=d["reversal"],citations=refs)
            text = (f"组内变化为{percent(d['within'],'个百分点')}，"
                    f"权重变化项为{percent(d['composition'],'个百分点')}。请核对各组分母占比。")
            return detail,text
    group = min(shifts, key=lambda k:(-shifts[k],k))
    amount = shifts[group]
    need(amount>0, "gain")
    magnitude = percent(amount,"个百分点") if rate else str(amount)+"次"
    return (dict(kind="segment",group=group,delta=str(amount),citations=refs),
            f"分组 {group} 升幅最大，上升{magnitude}。建议核实该组的记录覆盖范围。")


def explain(source,catalog,saved,expected):
    report = saved.report
    fact = report["measure"]
    delta = Fraction(fact["delta"])
    finding = report["finding"]
    refs = fact["citations"]
    if expected and delta*expected<=0:
        kind = "false_premise"
        text = "该前提不成立。按时间先后实际" + ("上升" if delta>0 else "下降" if delta<0 else "持平") + "。"
    elif not delta:
        kind,text = "stable","两期汇总值持平，无法从总量判断内部是否有变化。"
    elif saved.drill:
        return saved.drill
    elif finding:
        kind,refs = finding["kind"],finding["citations"]
        text = report["lines"][-1]["text"].split("这只能描述变化")[0]
    elif delta>0 and catalog.segments and saved.policy != "literal":
        finding,text = gain(source,catalog,saved)
        kind,refs = finding["kind"],finding["citations"]
    else:
        kind,text = "insufficient","当前授权证据只能说明汇总变化。"
    line = dict(text=text+"这些数据不足以判断原因。", sources=list(refs))
    return dict(report, finding=finding, explanation=dict(kind=kind,causal=False),
                lines=[line,*report["lines"]])
