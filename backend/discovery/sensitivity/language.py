"""Separate time demand, resource budgets, direction and magnitude."""
from fractions import Fraction as F
import re

from ..core import need
from .tools import Stress


TIME = re.compile(r"用时|耗时|作业时间|所需时间|处理时间|单位工时|工时需求|需要的时间")
BUDGET = re.compile(r"上限|限额|额度|预算|可用时间|可用工时")
PERCENT = re.compile(r"(?<![0-9.])([0-9]{1,6}(?:\.[0-9]{1,8})?)%")
GROUP = re.compile("g_[a-z0-9_]+")
PROBABILITY = re.compile("概率|成功率|几成把握|可能性")
CRITICAL = re.compile("稳健性?|临界点|临界值?|翻转|承受|最多能增加|能增加多少|余量|瓶颈")
UP = re.compile(r"增加|提高|增长|上升|上涨|变长|延长|上调|加|多|增加量|\+")
DOWN = re.compile(r"降低|减少|缩短|压缩|下降|下调|变短|减|少|削减|-")
RANGE = re.compile("上下浮动|正负|±|上下波动")
FILL = re.compile(r"每个组|每组|各组|所有组|全部组|单组|逐组|共享|总体|总|工时|时间|分钟|"
                  r"请问|请|如果|假如|假定|假设|那么|那|都|全|统一|同时|分别|各|只有|只|"
                  r"的|下|后|情况|最坏|最差|会|怎样|影响|结果|最|哪些|哪个|哪项|方案|组合|达标|可行|还能|可以|"
                  r"是否|能否|能|还|仍|保持|依然|怎么办|有|何时|发生|结论|在哪|什么|多少|是|"
                  r"呢|吗|了|呀|啊|,|;|。|\?")


def related(text,last):
    return bool("%" in text or PROBABILITY.search(text) or CRITICAL.search(text)
                or TIME.search(text) and (UP.search(text) or DOWN.search(text) or re.search("变化|偏差|浮动|波动",text))
                or last and text in ("为什么","为什么呢","怎么核算"))


def parse(text,last):
    need(not PROBABILITY.search(text),"sensitivity_probability","clarify")
    if last and text in ("为什么","为什么呢","怎么核算"):
        return last
    need(not re.search("核准|我的假设|跨来源",text),"sensitivity_source","clarify")
    groups = GROUP.findall(text)
    need(len(groups)<=1,"sensitivity_group","clarify")
    text = GROUP.sub("",text)
    group = groups[0] if groups else None
    values = PERCENT.findall(text)
    need(len(values)<=1,"sensitivity_amount","clarify")
    rest = PERCENT.sub("",text)
    critical = bool(CRITICAL.search(rest))
    # In "用时上限" the head noun denotes a budget. A fixed budget clause
    # can qualify a demand shock without authorizing an additional change.
    rest = re.sub(r"(?:用时|耗时|作业时间|处理时间)(?=上限|限额|预算)","",rest)
    rest = re.sub("可用时间|可用工时","额度",rest)
    if TIME.search(rest) and not group:
        rest = re.sub(r"(?:共享|每组|各组|总)?(?:工时)?(?:上限|额度|预算)(?:保持)?不变","",rest)
    if BUDGET.search(rest):
        pool = bool(re.search("共享|总",rest))
        local = bool(re.search("每组|单组|各组|逐组|每个组",rest))
        need(pool!=local and not group and not TIME.search(rest),"sensitivity_axis","clarify")
        axis = "pool_minutes" if pool else "group_minutes"
    elif TIME.search(rest):
        need(not re.search("共享|总",rest),"sensitivity_axis","clarify")
        axis = "demand"
    elif last and not re.search("上限|工时|时间|组|共享|增|降|少|多",rest):
        axis,group = last.axis,last.group
    elif critical and not re.search("上限|工时|时间",rest):
        axis = "demand"
    else:
        need(False,"sensitivity_axis","clarify")
    need(values or critical,"sensitivity_amount","clarify")
    rest = CRITICAL.sub("",rest)
    interval = bool(RANGE.search(rest))
    rest = rest.replace("多少","")
    up,down = bool(UP.search(rest)),bool(DOWN.search(rest))
    need(int(up)+int(down)+int(interval)<=1,"sensitivity_direction","clarify")
    for pattern in (TIME,BUDGET,RANGE,UP,DOWN,FILL):
        rest = pattern.sub("",rest)
    need(not rest,"sensitivity_axis","clarify")
    if not values:
        return last if last and (axis,group)==(last.axis,last.group) else Stress(axis,F(0),group=group)
    pct = F(values[0])
    if interval:
        down = axis!="demand"
    elif not up and not down and pct:
        need(last and last.percent and (axis,group)==(last.axis,last.group),
             "sensitivity_direction","clarify")
        down,interval = last.percent<0,last.interval
    return Stress(axis,-pct if down else pct,interval,group)
