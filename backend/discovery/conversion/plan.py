"""Pure, dimensioned resource constraints. No access to a session or storage."""
from dataclasses import dataclass,replace
from fractions import Fraction as F
import re

from ..core import need
from ..resources.language import number


@dataclass(frozen=True)
class Plan:
    pool_minutes: F | None = None
    group_minutes: F | None = None
    pool_count: int | None = None
    group_count: int | None = None
    assumption: F | None = None
    selected: str | None = None

    def __post_init__(self):
        for value in (self.pool_minutes,self.group_minutes):
            need(value is None or type(value) is F and value>=0,"time_budget","clarify")
        for value in (self.pool_count,self.group_count):
            need(value is None or type(value) is int and value>=0,"event_budget","clarify")
        need(self.assumption is None or type(self.assumption) is F and self.assumption>0,
             "rate","clarify")
        need(self.selected in (None,"approved","assumption"),"selection","clarify")

    def limits(self):
        return {k:str(v) for k,v in vars(self).items()
                if k not in ("assumption","selected") and v is not None}


def solve(plan,need_by_group,capacity,minutes):
    """Add one group at a time without collapsing independent constraint dimensions."""
    candidates = [((),0,F(0))]
    unknown = []
    for name,count in sorted(need_by_group.items()):
        if not count:
            continue
        rate = minutes[name]
        if rate is None:
            unknown.append(name)
            continue
        cost = count*rate
        if (count>capacity.get(name,count)
                or plan.group_minutes is not None and cost>plan.group_minutes
                or plan.group_count is not None and count>plan.group_count):
            continue
        candidates += [(names+(name,),n+count,t+cost) for names,n,t in candidates
                       if (plan.pool_count is None or n+count<=plan.pool_count)
                       and (plan.pool_minutes is None or t+cost<=plan.pool_minutes)]
    best = max(len(names) for names,_,_ in candidates)
    plans = [dict(groups=list(names),used=str(t),
                  left=str(plan.pool_minutes-t) if plan.pool_minutes is not None else None)
             for names,_,t in sorted(candidates) if names and len(names)==best]
    return dict(minutes={k:str(v) if v is not None else None for k,v in minutes.items()},
                unknown=unknown,plans=plans)


NUM = r"(?:[0-9]{1,9}(?:\.[0-9]{1,6})?|[零一二两三四五六七八九十]+)"
TIME = r"(?:小时|工时|分钟|钟头)"
EVENT = r"(?:次|单|件|笔|项|例|个)"
SCOPE = r"(?:每个组|每组|各组各|总工时|总共|总计|合计|一共|共享|共用|共)"
LINK = r"(?:(?:最多有|最多|不超过|上限|只剩|只有|只能用|限额|为|是|改为|改成|换成|调整为|需要|要|需|耗时|用|花|有|可用|不能超过))*+"
DIRECT = re.compile(rf"每(?:一)?({EVENT}){LINK}({NUM})({TIME})")
INVERSE = re.compile(rf"每({NUM})?({TIME})(?:能|可)?(?:做|完成|处理)?({NUM})({EVENT})")
QUOTIENT = re.compile(rf"({NUM})({TIME}|{EVENT})/({TIME}|{EVENT})")
LIMIT = re.compile(rf"({SCOPE})?{LINK}({NUM})({TIME}|{EVENT})")
SOURCE = re.compile(r"(?:只)?(?:按|用|采用|切换到)(?:我的|原来)?(假设|核准)(?:口径|数据|效率|值)?")
FILLER = re.compile(r"(?:[,;、?!。]|更正|改一下|如果|假设|假如|那么|那|同时|以及|并且|和|但|且|请问|请|帮我|"
                    r"哪些组|哪几个组|哪几组|哪一组|哪个组|哪组|谁|最多|同时|能让|能否|能|可以|让|几组|"
                    r"算算|算|按|达标|达到目标|呢|吗|吧|有多少组|下|还|再|可达标|能否)")


def quantity(token):
    if token.isascii():
        return F(token)
    value = number(token)
    need(value is not None,"quantity","clarify")
    return F(value)


def minutes(token,unit):
    return quantity(token)*(1 if unit=="分钟" else 60)


def parse(text,prior,*,aliases=()):
    """Consume the whole follow-up. Only named dimensions may be replaced."""
    if not re.search(TIME,text):
        if not prior or re.search("分母|同比|环比|按时间|反过来",text):
            return None
        if not re.search(r"核准|假设|每组|合计|上限|改为|改成|总共|[0-9]+(?:单|次|件|笔)",text):
            return None
    # Only an approved event alias can stand in for the rate's action.
    for alias in sorted(aliases,key=len,reverse=True):
        escaped = re.escape(alias)
        text = re.sub(rf"(每(?:{NUM})?{TIME}(?:能|可)?){escaped}(?={NUM}{EVENT})",
                      r"\g<1>做",text)
        text = re.sub(rf"每{escaped}(?:一|1)({EVENT})(?={LINK}{NUM}{TIME})",r"每\1",text)
    plan = prior or Plan()
    changes = {}
    def assign(key,value):
        need(key not in changes,"duplicate","clarify")
        changes[key] = value

    pos = 0
    while pos<len(text):
        if m := DIRECT.match(text,pos):
            assign("assumption",minutes(m[2],m[3]))
        elif m := INVERSE.match(text,pos):
            count = quantity(m[3])
            need(count>0,"rate","clarify")
            assign("assumption",minutes(m[1] or "1",m[2])/count)
        elif m := QUOTIENT.match(text,pos):
            first = bool(re.fullmatch(TIME,m[2]))
            need(first!=bool(re.fullmatch(TIME,m[3])) and quantity(m[1])>0,"rate","clarify")
            assign("assumption",minutes(m[1],m[2]) if first else minutes("1",m[3])/quantity(m[1]))
        elif m := LIMIT.match(text,pos):
            group = m[1] in ("每组","每个组","各组各")
            if not m[1] and prior:
                group_cap,pool_cap = ((plan.group_minutes,plan.pool_minutes)
                                      if re.fullmatch(TIME,m[3]) else (plan.group_count,plan.pool_count))
                need(group_cap is None or pool_cap is None,"ambiguous_limit","clarify")
                group = group_cap is not None
            prefix = "group_" if group else "pool_"
            if re.fullmatch(TIME,m[3]):
                assign(prefix+"minutes",minutes(m[2],m[3]))
            else:
                count = quantity(m[2])
                need(count.denominator==1 and m[1]!="总工时","event_budget","clarify")
                assign(prefix+"count",int(count))
        elif m := SOURCE.match(text,pos):
            assign("selected","approved" if m[1]=="核准" else "assumption")
        elif not (m := FILLER.match(text,pos)):
            need(False,"conversion_scope","clarify")
        pos = m.end()
    need(changes,"conversion_scope","clarify")
    if "assumption" in changes:
        changes.setdefault("selected",None)
    return replace(plan,**changes)
