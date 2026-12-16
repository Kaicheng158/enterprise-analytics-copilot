"""Keep the speaker's ordered comparison separate from the natural timeline."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
import re

from .business import DOWN, UP, direction, relative
from .comparison import Comparison, present
from .core import need
from .intent import month


def earlier(saved):
    return bool(saved.plan and saved.plan.earlier_first)


def ordered(saved):
    old,new = saved.report["periods"]
    return (old,new) if earlier(saved) else (new,old)


MONTH = r"上个?月|前一个月|前月|上上月|去年同期|上年同期"
FOLLOW = re.compile(
    rf"(?:那|所以)?(?P<before>{MONTH}|按时间顺序|按时间看)?[,、]?(?:为什么|为啥)"
    rf"(?P<after>{MONTH})?(?:会|还会)?(?:更|这么|那么)?(?P<word>{UP}|{DOWN})了?(?:呢|啊)?$"
)


def interpret(text):
    if m := FOLLOW.fullmatch(text):
        need(not (m["before"] and m["after"]), "ambiguous","clarify")
        return "reason",(m["before"] or m["after"],direction(m["word"]))
    if m := re.fullmatch(rf"(?:那|所以)?(?P<month>{MONTH})?(?:是|是不是|是否)?(?:更)?"
                         r"(?P<word>高|低|多|少)(?:了)?(?:多少|几次|吗|呢)(?:次)?",text):
        return "predicate",(m["month"],direction(m["word"]))
    if re.fullmatch(r"(?:那|所以)?(?:是)?(?:上升还是下降|下降还是上升|涨了还是跌了|高还是低)",text):
        return "view","same"
    if re.fullmatch(r"(?:请|看一下|看看)?(?:哪个组|哪一组|哪个分组|各组|分组|按分组|各分组)"
                    r"(?:的|对总体的|对整体的|拆解)?贡献(?:最大|多少|有多少|了多少|分别是多少)?(?:呢)?",text):
        return "parts",None
    if re.fullmatch(r"(?:那|再)?(?:反过来|反过来比|倒过来|换个方向|反向比较)(?:看|呢)?",text):
        return "view","flip"
    if re.fullmatch(r"(?:按)?(?:时间顺序|时间线|先后顺序)(?:看|比较)?(?:呢)?",text):
        return "view","chronological"
    m = re.fullmatch(r"(?:那|以|用|把)?(上个?月|前一个月|前月|上上月|去年同期|上年同期)"
                     r"(?:为|做|作|当作|作为)(?:基准|参照|基期|参照期)(?:呢)?",text)
    if m:
        return "anchor",m[1]
    if text in ("那上个月呢","那上月呢","那前一个月呢","那去年同期呢"):
        return "subject",text[1:-1]
    return None


def change_view(saved,action,value,terms):
    """A view cannot introduce a new period or reuse a prior yes/no assertion."""
    reverse = earlier(saved)
    as_percent = saved.relative
    if action=="view":
        if value=="flip":
            reverse = not reverse
        elif value=="chronological":
            reverse = False
    elif action in ("anchor","subject"):
        offset = (1 if value in ("上月","上个月") else
                  13 if value in ("去年同期","上年同期") else 2)
        target = month(saved.date,offset)
        old,new = saved.report["periods"]
        need(target in (old,new),"unbound_month","clarify")
        reverse = target==(new if action=="anchor" else old)
    elif action=="unit":
        need(value or saved.report["measure"]["unit"]=="share","comparison_unit","clarify")
        as_percent = value
    operator = "gap"
    if action=="predicate":
        operator = "gt" if value>0 else "lt"
    plan = Comparison(reverse,operator,None,False,None)
    raw = deepcopy(saved.report)
    raw["lines"] = [line for line in raw["lines"] if "comparison" not in line]
    raw.pop("explanation",None)
    report = present(raw,plan,terms)
    if as_percent:
        relative(report)
    drill = saved.drill
    if drill:
        drill = dict(drill,lines=[drill["lines"][0],*report["lines"]])
    return replace(saved,report=report,relative=as_percent,plan=plan,drill=drill)


def contextualize(report,saved):
    """The drill remains chronological. Render a separate directed premise."""
    if not earlier(saved):
        return report
    subject,reference = ordered(saved)
    fact = saved.report["measure"]
    delta = Fraction(fact["before"])-Fraction(fact["after"])
    direct = saved.report["lines"][0]
    need(direct["comparison"]["subject"]==subject and
         direct["comparison"]["reference"]==reference,"comparison_scope")
    # The prior verdict might have been 'no'. Restate the fact, not the verdict.
    text = direct["text"].removeprefix("不是，").removeprefix("是的，")
    text = text.removesuffix("这些数据不足以判断原因。")
    line = report["lines"][0]
    if report["explanation"]["kind"]=="false_premise":
        tail = "这个追问的前提不成立。现有证据不足以判断原因。"
    elif not delta:
        tail = "两期汇总相同，现有证据不足以判断原因。"
    else:
        tail = "按时间先后看，" + line["text"]
    # Distinguish the sources of the premise from the split investigation.
    line.update(text=text+tail, premise_sources=list(fact["citations"]))
    report["explanation"].update(subject=subject,reference=reference)
    return report
