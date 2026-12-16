"""Resolve compositional follow-ups. No row names, data or answer keys."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Request:
    units: frozenset[str] = frozenset()
    order: str | None = None
    ease: bool = False
    value: bool = False
    issue: str | None = None
    movement: str | None = None


# Lexical roles, not whole-question templates. Unknown modifiers cannot silently
# disappear into a wider query. Longest token wins ("百分点" vs "百分比").
ROLES = {
    "target": "达标 达到目标 达到标准 目标值 目标 指标门槛 门槛 达线 达成目标 及格线",
    "distance": "缺口 差距 距离 还差 差多少 差了 差 距 离 相差",
    "pp": "百分点 个点 百分点数",
    "events": "次数 次 事件数 几件 多少件 几单 多少单",
    "unclear": "百分比 百分之 相对 % 比例差",
    "far": "最远 最多 最大 最大幅度",
    "near": "最近 最少 最小 最接近 最接近的",
    "ease": "容易 轻松 简单 可行性 可行 难度 难不难 有把握 有希望 能不能达标 能达标 能否达标",
    "value": "净收益 回报 收益 利润 划算 投入产出比 盈利 赚钱 赚 省钱 成本 好处 投资回报率 roi",
    "negative": "不看 不是 不按 不用 不谈 不算 别管 别看 别算 不要 别 不考虑 忽略",
    "reset": "改看 但 只看 只按 改按 改成 改为 换成 换算成 而是",
    "higher": "增加 提高 提升 多做",
    "lower": "减少 降低 少做",
    "join": "和 与 以及 还有 同时 顺便 另外 并且 再看",
    "filler": """哪个组 哪一个组 哪一组 哪组 哪些组 哪个分组 哪个 各个组 各组 分组 每组 每个组
        谁 到底 现在 目前 大概 究竟 可不可以 想知道 哪边 哪里 哪些 组 怎么样 怎样 如何 有没有 请 请问 麻烦 帮我 我想 我们 你 能 帮忙 帮 给我 告诉我
        我 看一下 算一下 一下 看看 查查 看 查 算 按 用 以 只 先 单独 分别 补足 补齐 补
        才能 需要 尚需 要求 要 需 至少 最低 最高 保证 确保 还得 得 还 才 已经 未达标 达到 到
        相比 最 更 那么 那 再 如果 从 来 有 多 少 几 多少 钱 多少个 个 一共 是 的 都
        吗 呢 呀 啊 吧 了 说说 给 出 报 一下 需要的 显示 告诉 各自 这个 具体""",
}
WORDS = {word:role for role,items in ROLES.items() for word in items.split()}
TOKEN = re.compile("|".join(map(re.escape,sorted(WORDS,key=len,reverse=True)))+r"|[,;、。?!]|.")
CUES = re.compile("达标|目标|达线|门槛|够不够|可行|难度|容易|划算|净收益|投入产出|回报|利润|成本|赚|收益|roi|差几次|差多少次")


def parse(text, active=False):
    # Give full new comparisons and ordinary v5 unit changes back to their owner.
    if not CUES.search(text) and re.search(r"环比|同比|比上|比前|上月|上个月|前一个月|相差|高了|低了",text):
        return None
    tokens = TOKEN.findall(text)
    roles = {WORDS.get(token) for token in tokens}
    # Route constrained unit requests before a generic re-statement. The
    # parser below must still consume every modifier before any probe.
    constrained = re.search("限定|排除|剔除|筛选|忽略|只|仅|不含|按|用|查|算|给我",text)
    unit_fragment = (roles & {"pp","events","unclear"} and
                     (constrained or roles & {"reset","negative","distance","join"}))
    if not (unit_fragment or CUES.search(text)) and not (active and re.search(
            "百分点|百分比|次数|几次|多少次|缺口|远|近|把握|几件|几单|差多少|继续查|追查",text)):
        return None
    if active and text in ("继续查","继续追查","再追查"):
        return Request(frozenset({"events"}),ease=True)
    selected,excluded = set(),set()
    negate = False
    for token in tokens:
        role = WORDS.get(token)
        if negate and token in ("和","与","以及","、"):
            continue
        if token in ",;、。?!" or role in ("join","reset"):
            negate = False
        elif role=="negative":
            if negate:
                return Request(issue="scope")
            negate = True
        elif role is None:
            return Request(issue="scope")
        elif role!="filler":
            (excluded if negate else selected).add(role)
    if not selected:
        return Request(issue="cancel" if excluded else "scope")
    if selected & excluded & {"pp","events","ease","value"}:
        return Request(issue="scope")
    if {"far","near"} <= selected or {"higher","lower"} <= selected:
        return Request(issue="direction")
    if "ease" in selected and "最高" in text:
        return Request(issue="direction")
    if "unclear" in selected:
        return Request(issue="unit")
    order = next(iter(selected & {"near","far"}),None)
    # A request for distance is its own ranking objective. Ease alone may
    # suggest a nearest-gap proxy, but cannot reverse another objective.
    if not order and {"ease","distance"} <= selected:
        order = "far"
    movement = next(iter(selected & {"higher","lower"}),None)
    units = selected & {"pp","events"}
    ease,value = "ease" in selected,"value" in selected
    if order and not units and not ease and "value" not in selected:
        selected.add("distance")
    if not units and (ease or "distance" in selected or ("target" in selected and not value)):
        units = {"pp","events"} - excluded
    if not (units or ease or value):
        return Request(issue="unit")
    return Request(frozenset(units),order,ease,value,movement=movement)
