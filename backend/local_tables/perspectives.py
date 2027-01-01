"""Execute a bounded graph of independent breakdowns over one authorized row set."""
from decimal import Decimal, localcontext
from .live_evidence import METRICS, amount, ordered, usable, winners
from .ranking import candidate_panels

ADDITIVE = frozenset(("sales", "net", "gross", "returns", "units", "observed_units", "profit", "cost"))
_AXES = dict(item=("product", "商品"), group=("market", "地区"), category=("category", "品类"),
             month=("month", "月份"), quarter=("quarter", "季度"), year=("year", "年份"))


def _totals(panel):
    # Equality of amounts alone is insufficient, particularly on zero-value days.
    with localcontext() as ctx:
        ctx.prec = 60
        return sum(Decimal(row[1]) for row in panel["rows"]), sum(row[2] for row in panel["rows"])


def corroborate(report, result, views):
    """No extra queries or generated facts. Never pivot the primary referent."""
    main = report["panels"][0]
    metric = main["metric"]
    axes = [a for a in dict.fromkeys(views) if a != main["by"] and a in _AXES][:2]
    if not axes or metric not in ADDITIVE:
        return
    panels = {p["by"]: p for p in candidate_panels(result)
              if p["metric"] == metric and p["by"] in axes}
    expected = _totals(main)
    low = report["focus"]["order"] == "low"
    checked = []
    for axis in axes:
        p = panels.get(axis)
        en, zh = _AXES[axis]
        if not usable(p) or _totals(p) != expected:
            note = [f"Breakdown withheld · Cannot reconcile {en} coverage and totals for this scope.",
                    f"分组待核 · 按{zh}汇总的覆盖范围或合计无法核对，未作比较。"]
        else:
            rows = ordered(p, low)
            names = winners(rows)
            label = names[0] if len(names) == 1 else None
            value = amount(metric, rows[0][1], report["currency"])
            action = ("lowest", "最低") if low else ("highest", "最高")
            if p["groups"] == 1:
                action = ("only group", "仅一组")
            note = [f"Scope breakdown · Across this selection by {en}, {action[0]} {METRICS[metric][0]} "
                    f"was {value} ({label or str(len(names)) + ' tied'}). Independent of the primary ranking.",
                    f"同范围分组 · 对全部入选记录按{zh}汇总，{METRICS[metric][1]}{action[1]}为 {value}"
                    f"（{label or str(len(names)) + ' 组并列'}）。与主排名分别统计。"]
            report["panels"].append(p)
            checked.append(axis)
        report["insights"].append(note)
        report.setdefault("inquiry", []).append(note)
    if checked:
        report["context"]["views"] = checked
