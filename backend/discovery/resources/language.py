"""Compose a resource constraint from a bounded follow-up vocabulary."""
from dataclasses import dataclass
import re

from ..intent import normalize


@dataclass(frozen=True)
class Constraint:
    scope: str
    limit: int


@dataclass(frozen=True)
class Request:
    bound: Constraint | None = None
    movement: str | None = None
    issue: str | None = None


ROLES = {
    "each": "每个组 每一组 各组分别 每组 每组各 分别给每组",
    "shared": "总共 一共 共享 共用 统共 全部 合起来 全局 合计 总计 总量 总额 总上限 全部组共享 加起来 总数 总共只有",
    "higher": "多 多做 新增 增加 增补 多完成 多出 补齐 补",
    "lower": "少 减少 少做 降低 削减",
    "event_unit": "次 个 件 单 笔 张 例 项",
    "input": "工时 人时 小时 天 人 人天 人手 元 万元 块 钱 预算",
    "cap": "只能 只有 只够 最多 至多 仅有 上限 限额 不超过 能用 可用 额度 配额 还剩 剩余",
    "objective": "值得 投入 投 资源 投放 分配 优先 安排",
    "money": "净收益 利润 回报 收益 投入产出比 成本 赚钱 划算",
    "coverage": "尽量多 最多组数 最大化 组数 覆盖 同时 一起 几组 几个组 多少组",
    "target": "达标 达到目标 过线 达到门槛",
    "neutral": """如果 假如 若 假设 最 就 再 那 现在 目前 想 要 能 可以 够 给 能让 让 到
        有没有 哪些组 哪组 全组 哪 哪几组 哪一个组 哪一组 哪个组 哪个分组 哪些分组 所有组
        各组 谁 组 这个 条件下 情况下 怎么 多少 哪些 应该 该 是 有 能够 的 个组
        改成 改为 换成 变成 换到 调整 机会 空间 可调整 额外 还 允许 改善 改进
        和 与 以及 也 顺便 再看 看 看看 算算 帮我 请 请问 分 给 一点 到底 咱们 我们 你 我要 哪儿 哪里 先 大概
        呢 吗 吧 啊 了 用在 能不能 是否 能否 可以让 不变 下""",
}
WORDS = {word:role for role,items in ROLES.items() for word in items.split()}
NUM = re.compile(r"[0-9]+|[零一二两三四五六七八九十百千万]+")
SIGNAL = re.compile("资源|值得|投入|上限|额度|配额|总共|共用|合计|共享|每组|分配|只能|工时|人天|最多能让|尽量多")


def number(token):
    if token.isascii():
        return int(token) if len(token)<=9 else None
    digits = "零一二三四五六七八九"
    token = token.replace("两","二")
    if len(token)==1 and token in digits:
        return digits.index(token)
    if re.fullmatch("[一二三四五六七八九]?十[一二三四五六七八九]?",token):
        tens,ones = token.split("十")
        return (digits.index(tens) if tens else 1)*10+(digits.index(ones) if ones else 0)
    return None


def interpret(text,terms,event,prior,*,active=False):
    numeric = re.search(r"\d|[十两三四五六七八九零](?:次|件|单|人|小时)",text)
    if re.search("环比|同比",text) and not ("达标" in text or "目标" in text):
        return None
    if not (SIGNAL.search(text) or (numeric and ("达标" in text or "目标" in text))
            or (active and (numeric or re.search("收益|成本|利润|回报|几组|多少组|达标组数",text)))):
        return None
    aliases = {normalize(t) for t in terms[event]}
    vocabulary = sorted(set(WORDS)|aliases,key=len,reverse=True)
    roles,amounts = [],[]
    pos = 0
    while pos<len(text):
        if text[pos] in ",、;?!。":
            pos += 1
            continue
        # Grammar words containing a numeral take precedence over numerals.
        word = next((w for w in vocabulary if text.startswith(w,pos)),None)
        if word:
            roles.append("event" if word in aliases else WORDS[word])
            pos += len(word)
            continue
        match = NUM.match(text,pos)
        if not match:
            return Request(issue="scope")
        amounts.append(number(match[0]))
        roles.append("amount")
        pos = match.end()
    tags = set(roles)
    if {"each","shared"}<=tags or len(amounts)>1 or None in amounts:
        return Request(issue="bound")
    if {"higher","lower"}<=tags:
        return Request(issue="direction")
    movement = next(iter(tags & {"higher","lower"}),None)
    if "event_unit" in tags and "input" in tags:
        return Request(issue="unit")
    if "input" in tags:
        return Request(issue="conversion",movement=movement)
    scope = next(iter(tags & {"each","shared"}),None)
    if amounts:
        if roles.count("event_unit")>1:
            return Request(issue="unit")
        if "event_unit" not in tags and "event" not in tags:
            return Request(issue="unit")
        # A stated scope survives amount-only corrections.
        inherited = prior.scope if prior else "shared"
        bound = Constraint(scope or inherited,amounts[0])
    elif prior:
        bound = Constraint(scope or prior.scope,prior.limit)
    else:
        bound = None
    if "money" in tags:
        issue = "value"
    elif "objective" in tags and not tags & {"target","coverage"}:
        issue = "objective"
    elif not bound:
        issue = "limit"
    else:
        issue = None
    return Request(bound,movement,issue)
