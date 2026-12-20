"""Bind labelled operations topics to existing authorized summaries, never to a described join."""

import re

from .plan import answer
from .reader import Stop, check


# The body and title must both be covered. A location, number, exclusion or unknown
# term is not a free-form caption we can remove before choosing an aggregation.
VOCABULARY = """
主题 业务 目标 任务 问题 分析 诊断 评估 考察 调查 研究 对比 比较 对照 核对 量化 衡量 展示 请
依据 基于 结合 数据 根据 按 进行 分别 不同 各 各个 各类 与 及 以及 并 和 的 对 之间 在 间 下 其中 包括 等
全球 国家 区域 地区 市场 分布 差异 变化 整体 影响 因素 相关性 关联 关系 效率 效益 成本 费用 率
绩效 表现 竞争力 指标 管理 运营 服务 质量 水平 优化 提出 建议 制定 策略 改善 提升 构建 建模 模型 综合 评价
供应链 进口 跨境 物流 头程 至 从 产品 运输 方式 模式 起运地 起运国 原产地 目的地 目的国 目的市场 空运 海运 快递 陆运
关税 附加费 燃油 到岸 落地 延误 延迟 总 利润率 利润 毛利率
仓储 仓库 仓位 利用率 库存 周转率 周转 存储 储存 旺季 淡季 旺淡季 季节 拆解 分解 结构 构成
超龄 罚金 人工 人力 租金 具体 识别 通过 边际贡献 履约 订单 配送 距离 时效 时长 时间 准时率 客户 用户 满意度 承运商 非 会员 尾程 末端
otd csat prime non landed cost costs inbound shipping routes origin destination import mode modes transit time delays duty profit margin warehouse storage season seasons peak off markets market utilization turnover delivery service duration satisfaction distance carrier carriers scorecard compare and by vs assess air sea express
""".split()
TERMS = re.compile("|".join(
    rf"(?<![a-z]){word}(?![a-z])" if word.isascii() else word
    for word in sorted(VOCABULARY, key=len, reverse=True)
))
SCHEMA = re.compile(r"(?im)^[ \t]*(?:data structure|data schema|table schema|数据结构|表结构)[:：]?[ \t]*$")
IDENT = r"[A-Za-z]+(?:_[A-Za-z]+)+"
EDGE = re.compile(rf"[│ ─└├▶►→\t]*(?:{IDENT}|\[{IDENT}\]|[A-Za-z]+(?= +\[))")


def diagram(text):
    """Only a diagram of identifiers. A trailing instruction must not disappear."""
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    check(lines and re.fullmatch(IDENT, lines[0]) and re.search("[▶►→]", text), "clarify")
    for line in lines[1:]:
        check(line.startswith(("│", "└", "├")), "clarify")
        check(not re.search(r"[^│ ─└├▶►→\t]", EDGE.sub("", line)), "clarify")


def query(result, command):
    try:
        return answer(result, command)
    except Stop as exc:
        if str(exc) != "clarify":
            raise
        return None


MODES = (
    ("快递|express", {"express", "courier", "快递"}),
    ("空运|air", {"air", "空运"}),
    ("海运|sea", {"sea", "ocean", "海运"}),
    ("陆运", {"road", "truck", "陆运"}),
)


def mode_family(name):
    # Coverage only. Never merge labels or count an express service as two modes.
    tokens = set(re.findall(r"[a-z]+|[一-龥]+", name.casefold()))
    return next((family for family, words in MODES if tokens & words), None)


def topic(result, title):
    text = title.lower()
    check(len(text) <= 240 and not re.sub(
        r"[\s，。,.、()（）：:？?;；]", "", TERMS.sub(" ", text)), "clarify")
    def has(expr):
        return re.search(expr, text) is not None

    route = has("起运|原产|origin") and has("目的|destination")
    season = has("季节|旺淡季|seasons?") or (has("旺季|peak") and has("淡季|off peak"))
    delivery = has("(?<![a-z])prime(?![a-z])")
    # A second family's dependent metric cannot be silently projected away.
    check(sum((route, season, delivery)) == 1, "clarify")
    check(route or not has("起运|目的|原产|延误|关税|利润|毛利|附加费|运输|origin|destination|duty|profit|delays|margin"), "clarify")
    check(season or not has("利用率|周转|超龄|罚金|储存|仓储|边际贡献|季节|旺季|淡季|storage|utilization|turnover"), "clarify")
    check(delivery or not has("配送|满意度|时效|承运|距离|准时率|carrier|service|satisfaction|distance|csat|otd"), "clarify")
    gaps = []
    expected = {}
    if route:
        check(has("运输|mode|海运|空运|快递"), "clarify")
        report = query(result, "origin and destination by mode")
        extra = None
        if report:
            # Keep both the route-specific evidence and the unconditional comparison.
            modes = [p for p in report["panels"] if p["by"] == "mode"]
            report = dict(report, panels=[p for p in report["panels"] if p["by"] != "mode"])
            if modes:
                extra = dict(report, panels=modes)
            observed = {mode_family(r[0]) for p in modes for r in p["rows"]}
            if any(has(expr) and expr not in observed for expr, _ in MODES):
                gaps.append("mode")
        if has("利润|毛利|profit|margin"):
            gaps.append("realized_profit")
        expected = {"关税|duty": "duty", "延误|延迟|delays": "delay", "延误率|延迟率": "late_pct", "附加费": "surcharge"}
    elif season:
        report = query(result, "seasons")
        if report:
            report = dict(report, panels=[p for p in report["panels"] if p["by"] == "season"])
        extra = query(result, "seasons by market")
        if has("市场|market") and not extra:
            gaps.append("market")
        if has("边际贡献"):
            gaps.append("marginal")
        expected = {"周转|turnover": "turnover", "利用率|utilization": "util",
                    "拆解|分解|构成|结构": "part_1", "超龄|罚金": "long_storage"}
    else:
        check(not has("非|non") or text.count("prime") > 1, "clarify")
        report = query(result, "prime")
        extra = query(result, "carrier scorecard")
        if has("承运|carrier") and not extra:
            gaps.append("carrier")
        if has("距离|distance"):
            gaps.append("distance")
        expected = {"满意度|csat|satisfaction": "score", "准时|otd": "on_time_pct", "时长|duration": "duration"}

    available = {p["metric"] for p in (report or {}).get("panels", [])}
    if not report or any(has(expr) and metric not in available for expr, metric in expected.items()):
        gaps.append("unbound")
    if not report and extra:
        report, extra = extra, None
    return dict(text=title, report=report, missing=gaps,
                extra=dict(text=extra["topic"], report=extra) if extra else None)


def document(result, body):
    main, *metadata = SCHEMA.split(body)
    lines = [line.strip() for line in main.splitlines() if line.strip()]
    if not lines or not all(re.fullmatch(r"[^:：]+[:：][^:：]+", s) for s in lines):
        return None
    if not re.search(r"仓储|运输|履约|配送|origin|seasons?|prime", main, re.I):
        return None
    check(len(lines) <= 12 and len(metadata) <= 1, "clarify")
    if metadata:
        diagram(metadata[0])
    return [topic(result, s) for s in lines]
