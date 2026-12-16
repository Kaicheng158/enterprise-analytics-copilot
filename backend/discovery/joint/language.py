"""Bind complete percentage clauses to named coordinates, never by position."""
from dataclasses import replace
from fractions import Fraction as F
import re

from ..core import need
from ..sensitivity.language import GROUP,RANGE
from .tools import Scenario

BRIEF = re.compile("只说|只看(?=最稳)|只要|简短|简要|简答|一句话|精简|直接说|只告诉我")
DETAIL = re.compile("展开|复核|细节|明细|每个组合|详细|逐项|逐个|翻转原因")
EDIT = re.compile("更正|纠正|改为|改成|换成|其余不变|其他不变")
REST = re.compile("核验原候选|回到原案|查看原候选|恢复原案")
COORDINATES = {
    "demand":r"(?:各组|每组|所有组|各个组)?(?:用时|耗时|单位工时|所需工时|作业时间|处理时间|工时需求)",
    "pool_minutes":r"(?:共享|总|共用)(?:工时|时间|用时|可用时间)?(?:上限|限额|额度|预算)?",
    "group_minutes":r"(?:每组|逐组|单组|各组)(?:(?:工时|时间|用时)?(?:上限|限额|额度|预算)|工时)",
}
COORD = "|".join(f"(?P<{name}>{COORDINATES[name]})" for name in ("group_minutes","pool_minutes","demand"))
CLAUSE = re.compile(rf"(?:如果|假如|假设|那么|那|把|将|更正|纠正|同时|且|并且|再把|和|而|但|以及)*"
                    rf"(?:{COORD})(?:都|也|均|统一|则|改为|改成|换成|调整为|更正为|只)*"
                    r"(?P<op>增加|延长|上升|上调|提高|上涨|增长|减少|缩短|降低|下降|下调|削减|多|少|加|减|\+|-)"
                    r"(?P<pct>[0-9]{1,6}(?:\.[0-9]{1,8})?)%")
DOWN = {"减少","缩短","降低","下降","下调","削减","少","减","-"}
DISPLAY = re.compile("最稳健|最稳|稳健性|原因|理由|方案|组合|看|要|请|给我|告诉我|为什么|怎么选|"
                     "怎么|哪种|哪个|哪些|谁|能否|是否|可行|能|还|仍|可以|达标|会|怎样|如何|结果|"
                     "核算|计算|过程|解释|算式|证据|结论|一下|说|的|和|与|呢|吗|了|呢|吧|[,;、?。]")


def related(text,active):
    if REST.search(text) or ("%" not in text and re.search(r"[0-9]+(?:分钟|小时|次)",text)):
        return False
    # A fresh named group or bounded one-factor range belongs to v13.
    if text.count("%")==1 and (GROUP.search(text) or RANGE.search(text)):
        return False
    return bool(text.count("%")>=2 or BRIEF.search(text) or DETAIL.search(text)
                or active and ("%" in text or EDIT.search(text) or "最稳" in text
                                or text in ("为什么","为什么呢","怎么核算")))


def parse(text,prior):
    need(not re.search("成功率|概率|几成把握",text),"sensitivity_probability","clarify")
    need(not re.search("核准|假设的|跨来源",text),"sensitivity_source","clarify")
    brief,detail = bool(BRIEF.search(text)),bool(DETAIL.search(text))
    need(not (brief and detail),"joint_scope","clarify")
    view = "brief" if brief else "detail" if detail or text in ("为什么","为什么呢","怎么核算") else "summary"
    updates = {}
    def bind(match):
        key = next(k for k in COORDINATES if match[k])
        need(key not in updates,"joint_conflict","clarify")
        updates[key] = F(match["pct"])*(-1 if match["op"] in DOWN else 1)
        return ","
    rest = CLAUSE.sub(bind,text)
    editing = bool(EDIT.search(text))
    for pattern in (EDIT,BRIEF,DETAIL,DISPLAY):
        rest = pattern.sub("",rest)
    need(not rest and text.count("%")==len(updates),"joint_scope","clarify")
    if not updates:
        need(not editing,"joint_scope","clarify")
        return prior or Scenario(),view
    if editing:
        need(prior,"joint_reference","clarify")
    base = prior if prior and (editing or len(updates)==1) else Scenario()
    return replace(base,**updates),view
