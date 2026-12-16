"""Ground an untrusted, span-only semantic proposal in a bounded utterance."""
from dataclasses import dataclass
from fractions import Fraction as F
import re

from ..core import need
from ..joint.language import DOWN,EDIT

DIGITS = "零一二三四五六七八九"
HAN = r"(?:一百|[一二两三四五六七八九]?十[一二三四五六七八九]?|[零一二两三四五六七八九])"
NUMBER = rf"(?:[0-9]{{1,6}}(?:\.[0-9]{{1,8}})?|{HAN})"
AMOUNT = rf"(?:百分之{NUMBER}|{NUMBER}%|半成|{NUMBER}成半?)"
UNIT = r"(?:每(?:一个|个|一)?|单)(?:单|件|笔|次|台|项|份|案|票|宗|人次|条|批|箱|辆|张)"
TIME = r"(?:用时|耗时|所需时间|所需工时|处理时间|作业时间|工时需求|花的时间)"
RATE = r"(?:效率|处理速度|(?:每小时|单位时间|每分钟)(?:的)?(?:产出|产量|处理量|完成量|单量))"
SUBJECT = {
    "pool_minutes":r"(?:(?:大家|所有组|全体|我们)(?:可用的?)?)?(?:(?:总共|共用|共有|总|共享)(?:可用的?)?(?:工时|时间|时长)(?:上限|预算|额度|限额)?|(?:共享|总)(?:上限|预算|额度|限额))",
    "group_minutes":r"(?:每个组|每组|各组|逐组|单组)(?:可用的?)?(?:工时|时间|用时)?(?:上限|预算|额度|限额)",
    "rate":rf"(?:整体|每组|各组)?{RATE}",
    "demand":rf"(?:{UNIT}|各组|每组|单件)?的?{TIME}",
    "pace":rf"(?:{UNIT}|各组|大家|每组|整体|(?=变?[快慢]))",
}
HEAD = "|".join(f"(?P<{k}>{v})" for k,v in SUBJECT.items())
CLAUSE = re.compile(rf"(?:{HEAD})(?:都|也|均|统一|改为|改成|调整为|更正为|再)*"
                    r"(?P<op>变慢|变快|慢|快|增加|提高|增长|上升|多|加|上涨|延长|上调|降低|缩减|减少|"
                    r"缩短|下降|下调|少|减|削减|下滑|提升|压缩|\+|-)(?:了)?"
                    rf"(?P<number>{AMOUNT})")
LINK = re.compile(r"(?:(?:我)?(?:指的是|说的是|是说|指)|如果|假如|假设|那|把|将|更正|纠正|同时|并且|并|且|和|而|但是|但|以及|[,;、])+")
TAIL = re.compile(r"(?:(?:其他|其余)不变|还|仍|能否|可以|可|能|保住|保留|达标|哪些|哪个|哪两组|哪两个组|"
                  r"组合|方案|组|有|会|怎样|怎么样|可行|吗|呢|请问|[,;、?。])+")
CHOICE = re.compile(rf"(?:我)?(?:说的是|是说|指的是|指|选|按|看|用|是)?(?P<kind>{RATE}|(?:{UNIT})?{TIME})(?:来?算|计算)?")
CANCEL = re.compile(r"(?:算了|取消|撤销|放弃|不改了)(?:这次|本次|刚才的)?(?:修改|更正|追问|变化|情景)?")
CUE = re.compile(rf"(?:半|[零一二两三四五六七八九十0-9])成|百分之|慢|快|{RATE}|"
                 rf"(?:{UNIT}|总共可用|大家可用).*%")
OPTIONS = ("duration","rate")
REPLY = re.compile(r"(?:我)?(?:指的是|说的是|是说|指)")


def percent(raw):
    if raw=="半成":
        return F(5)
    tenths = "成" in raw
    digits = raw.removeprefix("百分之").rstrip("%").split("成")[0].replace("两","二")
    if digits=="一百":
        n = 100
    elif "十" in digits:
        a,b = digits.split("十")
        n = 10*DIGITS.index(a or "一")+DIGITS.index(b or "零")
    elif digits in DIGITS:
        n = DIGITS.index(digits)
    else:
        n = F(digits)
    return F(10*n+5*raw.endswith("半") if tenths else n)


@dataclass(frozen=True)
class Proposal:
    operation: str
    spans: tuple = ()


def propose(text,pending):
    """The planner can propose span positions, never a numeric value or a tool result."""
    choice = CHOICE.fullmatch(text)
    if choice:
        return Proposal("rate" if re.fullmatch(RATE,choice["kind"]) else "duration")
    if CANCEL.fullmatch(text):
        return Proposal("cancel")
    spans = tuple(m.span() for m in CLAUSE.finditer(text))
    # A single named correction fills a slot instead of dropping the remaining coordinates.
    operation = "edit" if EDIT.search(text) or pending and len(spans)==1 else "test"
    return Proposal(operation,spans)


def bind(text,plan,goal,pending):
    """Consume the whole utterance, checking both spans and unclaimed text."""
    need(type(plan) is Proposal and type(plan.operation) is str and type(plan.spans) is tuple,"invalid_plan")
    op = plan.operation
    if op in OPTIONS:
        m = CHOICE.fullmatch(text)
        need(m and not plan.spans and bool(re.fullmatch(RATE,m["kind"]))==(op=="rate"),"invalid_plan")
        return {}
    if op=="cancel":
        need(not plan.spans and CANCEL.fullmatch(text),"invalid_plan")
        return {}
    need(pending or not REPLY.match(text),"spoken_reference","clarify")
    require_revision = EDIT.search(text) or pending and len(plan.spans)==1
    need(op==("edit" if require_revision else "test"),"invalid_plan")
    need(0<len(plan.spans)<=3,"spoken_scope","clarify")
    pos,changes = 0,{}
    for span in plan.spans:
        need(type(span) is tuple and len(span)==2 and all(type(x) is int for x in span),"invalid_plan")
        a,b = span
        need(pos<=a<b<=len(text),"invalid_plan")
        need(pos==a or LINK.fullmatch(text,pos,a),"spoken_scope","clarify")
        m = CLAUSE.fullmatch(text,a,b)
        need(m,"invalid_plan")
        pos = b
        kind = next(k for k in SUBJECT if m[k] is not None)
        axis = "demand" if kind in ("rate","pace") else kind
        need(axis not in changes,"joint_conflict","clarify")
        verb = m["op"]
        need((kind=="pace")==bool(re.search("慢|快",verb)),"spoken_scope","clarify")
        down = verb in DOWN or verb in ("压缩","下滑","缩减","变快","快")
        value = percent(m["number"])*(-1 if down else 1)
        changes[axis] = (kind,value)
    need(pos==len(text) or TAIL.fullmatch(text,pos),"spoken_scope","clarify")
    need(goal==2 or "两" not in text[pos:],"spoken_goal","clarify")
    return changes
