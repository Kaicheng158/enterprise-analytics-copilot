"""Compare product objectives on the complete, scoped population before windowing.

No prompt matching or provider calls. The signed primary ranking stays authoritative.
"""
from decimal import Decimal, InvalidOperation, localcontext

from .live_evidence import DEMAND, METRICS, amount
from .ranking import candidate_panels, limits_for


_ADDITIVE = (*DEMAND, "net", "gross", "sales", "profit")
_GAP = ("Cross-check · Match the product list, row counts and totals, including rounding, before combining ranks.",
        "同步核对 · 请核对各指标的商品清单、行数、合计和舍入差异，再合并排名。")


def _objectives(main, goals, panels):
    # The explicit conjunction takes precedence. Do not turn diagnostic lows,
    # weighted rates or a missing requested measure into a high-sales strategy.
    if len(goals) > 1:
        if main not in goals or any(k not in _ADDITIVE or v != "high" for k, v in goals.items()):
            return ()
        return (main, *(k for k in goals if k != main))
    money = ("profit", "net", "sales", "gross")
    alternatives = money if main in DEMAND else ("net", *DEMAND) if main == "gross" else DEMAND
    other = next((k for k in alternatives if k in panels), None)
    return (main, other) if other else ()


def _verified_values(data, panels, metrics):
    """Prove the same labels, support, additive totals and financial identities."""
    checks = []
    if "profit" in metrics:
        checks.append(("sales", "cost", "profit"))
    if "net" in metrics or "gross" in metrics:
        checks.append(("gross", "returns", "net"))
    needed = set(metrics).union(*checks)
    # Supporting amounts may not be plotted. Only the already-scoped source can
    # supply a missing operand. A target always needs a complete report panel.
    source = {p["metric"]: p for p in candidate_panels(data) if p["by"] == "item" and p["metric"] in needed}
    support, values = None, {}
    for key in needed:
        p = source.get(key)
        if not p or (key in metrics and key not in panels) or (key in panels and panels[key] != p):
            return None
        rows = p["rows"]
        counts = {r[0]: r[2] for r in rows}
        if (len(rows) != p["groups"] or len(counts) != len(rows) or "∅" in counts
                or any(type(n) is not int or n <= 0 for n in counts.values())
                or (support is not None and counts != support)):
            return None
        support = counts
        if p["value"] is None or any(r[1] is None for r in rows):
            return None
        column = {r[0]: Decimal(r[1]) for r in rows}
        if not all(n.is_finite() for n in column.values()) or sum(column.values()) != Decimal(p["value"]):
            return None
        if key in (*DEMAND, "gross", "returns") and any(n < 0 for n in column.values()):
            return None
        values[key] = column
    for a, b, c in checks:
        if any(v - values[b][name] != values[c][name] for name, v in values[a].items()):
            return None
    return {m: values[m] for m in metrics}


def _ranks(values):
    """Competition ranking: two joint firsts are followed by third."""
    position = {}
    for i, value in enumerate(sorted(values.values(), reverse=True), 1):
        position.setdefault(value, i)
    return {name: position[v] for name, v in values.items()}


def _finding(report, data, panels, metrics):
    with localcontext() as ctx:
        ctx.prec = 64
        try:
            values = _verified_values(data, panels, metrics)
        except InvalidOperation:
            values = None
    if not values:
        return _GAP
    rankings = {k: _ranks(v) for k, v in values.items()}
    primary, *others = metrics
    leaders = [name for name, rank in rankings[primary].items() if rank == 1]
    if len(leaders) != 1:
        return None  # the original report already identifies the tie
    leader, = leaders
    population = len(rankings[primary])
    if all(rankings[k][leader] == 1 for k in others):
        return None  # no reversal of the original choice
    en, zh = [], []
    for k in metrics:
        rank = rankings[k][leader]
        tied = sum(i == rank for i in rankings[k].values()) > 1
        en.append(f"{METRICS[k][0]} {'joint ' if tied else ''}#{rank}")
        zh.append(f"{METRICS[k][1]}{'并列' if tied else ''}第 {rank} 名")
    english = f"Cross-check · Among {population} products here, {leader} ranks " + ", ".join(en) + "."
    chinese = f"同步核对 · 当前 {population} 款商品中，{leader} 的" + "、".join(zh) + "。"
    # Unequal selling dates and row exclusions permit descriptive positions only.
    if data.get("item_dates_aligned") is not True:
        return (english + " Compare the same selling days to check whether these positions hold.",
                chinese + "请按相同的在售日期复核名次。")
    if limits_for(data, "item"):
        return (english + " These positions only describe the retained rows. Check the exclusions.",
                chinese + "名次仅反映保留行，请核实排除的记录。")
    # Find the smallest k where the requested top-k lists overlap. Use only
    # positive amounts, include all ties and never silently replace the objective.
    depth = {name: max(r[name] for r in rankings.values()) for name in rankings[primary]
             if all(v[name] > 0 for v in values.values())}
    if not depth:
        return (english + " No product is positive on every measure.",
                chinese + "没有一款商品在这些指标上都为正。")
    k = min(depth.values())
    shared = [name for name, d in depth.items() if d == k]
    options, cn = f"{len(shared)} products", f"{len(shared)} 款商品"
    if len(shared) == 1:
        name = shared[0]
        details = [amount(m, str(values[m][name]), report["currency"]) for m in metrics]
        options = name + " · " + ", ".join(f"{METRICS[m][0]} {v}" for m, v in zip(metrics, details))
        cn = name + "，" + "、".join(f"{METRICS[m][1]} {v}" for m, v in zip(metrics, details))
    return (english + f" Among products positive on every measure, the first overlap is at rank {k} "
            f"or better on each, including ties ({options}). Check actual gaps before deciding.",
            chinese + f"若每项都要求正值，各项放宽到前 {k} 名（含并列）才有交集，涉及 {cn}。请再对比实际差额。")


def investigate(report, data, goals, *, enabled):
    """Add one bounded cross-check, leaving the lead, panels and decision intact."""
    if not enabled:
        return
    focus = report["focus"]
    main = focus["metric"]
    inquiry = report["context"].get("inquiry", {})
    if (focus["by"] != "item" or main not in _ADDITIVE or focus["order"] != "high"
            or inquiry.get("loss") or inquiry.get("independent")):
        return
    # A restricted single-objective comparison without a requested inquiry
    # must not acquire an unsolicited second objective after a scope change.
    if len(goals) < 2 and report.get("ranking_limits") and not report.get("inquiry"):
        return
    panels = {p["metric"]: p for p in report["panels"] if p["by"] == "item"}
    metrics = _objectives(main, goals, panels)
    if not metrics or panels[main]["groups"] < 2:
        return
    # Original handlers already surface these defects. Do not synthesize a
    # second recommendation or claim a verified compromise when they apply.
    if any(data["issues"].get(k) for k in ("price_gap", "volume_gap", "cost_gap", "incomplete_cost",
                                           "order_grain", "order_fee_basis", "charge_basis", "refund_basis")):
        return
    finding = _finding(report, data, panels, metrics)
    if finding:
        pair = list(finding)
        # Preserve the primary answer and original driver evidence, then put
        # the cross-check before any closing decision. Keep a strict joint
        # result immediately followed by its optional, less strict comparison.
        notes = report["insights"]
        if len(goals) > 1:
            index = notes.index(report["inquiry"][-1]) + 1 if report.get("inquiry") else 1
        else:
            index = max(1, len(notes) - int(bool(report["context"].get("decision"))))
        notes.insert(index, pair)
        report.setdefault("inquiry", []).append(pair)
