"""Conservative surface vocabulary for the interactive monthly entry point."""
import re

from .core import need
from .intent import matches, normalize


# Consume every token. Deleting unknown words could turn an exclusion into
# an inclusion, a filtered question into a total or a fiscal month into a month.
WORDS = frozenset("""
不看 别看 不要 排除 忽略 而非 改看 除了 去掉 仅看 只看 筛选 不含 剔除
上月 上个月 上个完整月 上完整月 环比 同比 前一个月 再前一个月 前月 前个月
去年同期 上年同期 本月 本月至今 这个月 当月 最近 这段时间
占比 比例 比率 成功率 总量 次数 总数 每百个 每100个 概率 机会 几率
更加容易 更加难 更容易 更难 可能性 总共 一共 合计 几次 多少次 发生
当中 之中 中 里 的 在 占 有多少 多少 是不是 有没有 是否 相比 对比 比 跟 与 和 还是
变小 变大 下滑 下降 上升 增加 减少 变好 变差 持平 变化 变 少 多 高 低
请 麻烦 帮忙 能不能 能否 可以 帮我 看一下 问一下 请问一下 一下 呀 啊 吧 帮 看 查 查查 统计一下
怎么样 怎样 怎么 如何 表现 请问 帮我 看看 查一下 分析一下 有 了 呢 吗
""".split())
PUNCTUATION = re.compile(r"[,。.!?、:；;]")


PRIORITY = re.compile(
    r"[,。]?(?:如果|若|假如)(?:下降|下滑|减少)[,]?(?:先|优先)(?:看|查|分析)"
    r"(分组|构成|结构|分群)[。.!?]?$"
)
CONTAINERS = {"中", "之中", "里", "当中"}
PER = {"每百个", "每100个"}


def check_roles(tokens, terms, aliases, catalog):
    """Match the directed relation before looking up permission for that pair."""
    positions = []
    for index, token in enumerate(tokens):
        fields = aliases.get(token)
        if fields:
            need(len(fields) == 1, "direction", "clarify")
            positions.append((index, next(iter(fields))))

    # The frozen resolver matches substrings. Reject any extra alias it would
    # introduce (e.g. a short field name hidden inside a longer one).
    mentioned = matches("".join(tokens), terms, terms)
    need(mentioned == {k for _, k in positions}, "direction", "clarify")
    roles = CONTAINERS | PER | {"占", "在"}
    relation = [i for i, t in enumerate(tokens) if t in roles]
    bases = set(terms) - {a for a, _ in catalog.ratios} if catalog.ratios else set()
    if not relation:
        # A lone event may be completed with a server-offered population.
        # Juxtaposition and conjunction do not assign a denominator.
        need(not (mentioned & bases), "direction", "clarify")
        return

    need(len(positions) == 2, "direction", "clarify")
    (i, left), (j, right) = positions
    between = [t for t in tokens[i+1:j] if t != "，"]
    markers = [tokens[k] for k in relation]
    tail = tokens[j+1:j+2]
    if between == ["占"] and markers == ["占"]:
        event, base = left, right
    elif between == ["在"] and tail and tail[0] in CONTAINERS and markers == ["在", tail[0]]:
        event, base = left, right
    else:
        # A population may be topicalized or quantified. The event must
        # follow the complete population phrase, never the other way around.
        prefix = tokens[i-1] if i and tokens[i-1] in PER | {"在"} else None
        middle = between.copy()
        container = middle.pop(0) if middle and middle[0] in CONTAINERS else None
        need(container or prefix in PER, "direction", "clarify")
        need(markers == [x for x in (prefix, container) if x], "direction", "clarify")
        need(all(t in {"的", "有多少", "有", "多少", "发生", "了"} for t in middle),
             "direction", "clarify")
        event, base = right, left
    need((event, base) in catalog.ratios and base in bases, "direction", "clarify")


def bind_utterance(question, terms, catalog):
    """Allow exact event+rate shorthand, without guessing a denominator."""
    need(type(question) is str and 0 < len(question.strip()) <= 400, "unsupported", "clarify")
    need(set(terms) == {k for k, _ in catalog.units} and all(
        type(aliases) in (list, tuple) and 0 < len(aliases) <= 16 and
        all(type(x) is str and 0 < len(x.strip()) <= 48 and x.isprintable() for x in aliases)
        for aliases in terms.values()), "glossary")
    aliases = {}
    for field, names in terms.items():
        for name in names:
            aliases.setdefault(normalize(name), set()).add(field)
    events = {normalize(t) for name, _ in catalog.ratios for t in terms[name]}
    # Sort longest first so that a phrase such as "去年同期" stays intact.
    tokens = sorted(WORDS | set(aliases), key=lambda t: (-len(t), t))
    text = normalize(question)
    preference = None
    suffix = PRIORITY.search(text)
    if suffix:
        preference = "composition" if suffix[1] in ("构成", "结构") else "segment"
        need(catalog.segments and (preference != "composition" or catalog.allow_mix),
             "priority", "clarify")
        text = text[:suffix.start()]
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
    check_roles(bound, terms, aliases, catalog)
    canonical = "".join("占比" if t == "占" else t for t in bound)
    need(matches(canonical, terms, terms) == matches(text, terms, terms), "direction", "clarify")
    return canonical, preference
