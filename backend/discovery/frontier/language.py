"""Bind explicit scope, units and optional preferences to a typed request."""
from dataclasses import replace
import re

from ..core import need
from .tools import Request


VOCAB = {
    "pool":"共享 总 总共 合计 共用",
    "group":"每组 单组 逐组 各组 每个组",
    "minutes":"分钟 工时 时间",
    "count":"次 次数 单数",
    "join":"同时 一起 一并 都 联合 共同 和 与 及 以及 、",
    "move":"调 调整 改 改变 增加 提高 放宽 上调 加 提升 追加 改动 多给",
    "prefer":"优先 优先考虑 尽量",
    "less":"少 少加 少增 最少 最小 最低",
    "pin":"保留原分配 保持原分配 不重排",
    "free":"允许重排 重新分配 重排",
    "other":"""如果 假设 允许 可否 能 可以 能够 那么 那 让 若 可 换成 改为 改成
               额度 上限 限额 限制 资源 预算 的 有 哪些 哪几种 方案 组合 怎么 如何
               安排 分配 需要 需 要 还 多少 各 分别 至少 才 达标 呢 吗 该 可以吗
               各自 什么 请 请问 看看 对比 比较 增量 下 情况 原 条件 按 再 就 也 了
               时 会 怎样 有哪些 结果 有什么 选择 取舍 , ; ? 。""",
}
WORDS = {w:k for k,items in VOCAB.items() for w in items.split()}
TOKEN = re.compile("|".join(map(re.escape,sorted(WORDS,key=len,reverse=True)))+"|.")
JOINT = re.compile("一起|同时|一并|联合|共同|两种|两个")
MOVE = re.compile("调|改|增加|提高|放宽|加|提升|多给|怎么|如何|方案|组合|增量")
POOL = re.compile("共享|总|合计|共用")
GROUP = re.compile("每组|单组|逐组|各组|每个组")


def parse(text,goal,active):
    if text in ("取消偏好","没有偏好","不设偏好","不分先后"):
        need(active,"axes","clarify")
        return replace(active,preference=None)
    if active and text in ("怎么选","哪个更好","哪种好","如何选择"):
        need(active.preference,"preference","clarify")
        return active
    if active and text in ("为什么","为什么呢","怎么核算","有哪些取舍","对比一下"):
        return active
    pair = bool(POOL.search(text) and GROUP.search(text))
    priority = bool(re.search("优先|尽量|偏好",text))
    if not goal and not pair:
        return None
    if not priority and not ((pair or JOINT.search(text)) and MOVE.search(text)):
        return None
    if not priority and re.search(r"[0-9]+(?:分钟|小时|次|单)",text) and not JOINT.search(text):
        return None
    need(goal and not goal.compare,"missing_goal","clarify")
    roles = set()
    for token in TOKEN.findall(text):
        need(token in WORDS,"axes","clarify")
        roles.add(WORDS[token])
    units = roles & {"minutes","count"}
    need(len(units)<=1,"axes","clarify")
    unit = next(iter(units),goal.resource.split("_")[1])
    scopes = roles & {"pool","group"}
    if priority:
        need(active and len(scopes)==1 and {"prefer","less"}<=roles
             and (not units or active.unit==unit) and not roles & {"pin","free"},"preference","clarify")
        return replace(active,preference=next(iter(scopes))+"_"+active.unit)
    need(pair and "join" in roles and "move" in roles,"axes","clarify")
    need(not {"pin","free"}<=roles,"axes","clarify")
    if "free" in roles:
        goal = replace(goal,keep=False,option=None)
    if "pin" in roles:
        goal = replace(goal,keep=True)
    return Request(goal,unit)
