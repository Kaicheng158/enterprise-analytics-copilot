"""Conservative surface vocabulary for the interactive monthly entry point."""
import re

from .core import need
from .intent import normalize


# Consume every token. Deleting unknown words could turn an exclusion into
# an inclusion, a filtered question into a total or a fiscal month into a month.
WORDS = frozenset("""
不看 别看 不要 排除 忽略 而非 改看 除了 去掉 仅看 只看 筛选 不含 剔除
上月 上个月 上个完整月 上完整月 环比 同比 前一个月 再前一个月 前月 前个月
去年同期 上年同期 本月 本月至今 这个月 当月 最近 这段时间
占比 比例 比率 成功率 总量 次数 总数 每百个 每100个 概率 机会 几率
更加容易 更加难 更容易 更难 可能性 总共 一共 合计 几次 多少次 发生
当中 中 里 的 在 有多少 多少 是不是 有没有 是否 相比 对比 比 跟 与 和 还是
变小 变大 下滑 下降 上升 增加 减少 变好 变差 持平 变化 变 少 多 高 低
怎么样 怎样 怎么 如何 表现 请问 帮我 看看 查一下 分析一下 有 了 呢 吗
""".split())
PUNCTUATION = re.compile(r"[,。.!?、:；;]")


def bind_utterance(question, terms, catalog):
    """Allow exact event+rate shorthand, without guessing a denominator."""
    need(type(question) is str and 0 < len(question.strip()) <= 400, "unsupported", "clarify")
    need(set(terms) == {k for k, _ in catalog.units} and all(
        type(aliases) in (list, tuple) and 0 < len(aliases) <= 16 and
        all(type(x) is str and 0 < len(x.strip()) <= 48 and x.isprintable() for x in aliases)
        for aliases in terms.values()), "glossary")
    aliases = {normalize(t) for names in terms.values() for t in names}
    events = {normalize(t) for name, _ in catalog.ratios for t in terms[name]}
    # Sort longest first so that a phrase such as "去年同期" stays intact.
    tokens = sorted(WORDS | aliases, key=lambda t: (-len(t), t))
    text = normalize(question)
    bound = []
    pos = 0
    while pos < len(text):
        if PUNCTUATION.match(text, pos):
            bound.append("，")
            pos += 1
            continue
        token = next((t for t in tokens if text.startswith(t, pos)), None)
        need(token is not None, "unsupported", "clarify")
        bound.append(token)
        pos += len(token)
        if token in events and text.startswith("率", pos):
            bound.append("比例")
            pos += 1
    return "".join(bound)
