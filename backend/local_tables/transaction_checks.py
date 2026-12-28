"""Reconcile scoped, full-population evidence before the report is windowed."""
from decimal import Decimal, localcontext

from .live_evidence import METRICS, amount, ordered, winners

_GAP = ["Risk check · Figures do not reconcile. Match product rows and verify rounding before deciding.",
        "风险核对 · 同款的行数或金额无法对齐，请核对筛选范围与金额精度，暂缓判断。"]


def inspect(report, *, stress):
    """Return extra checks or a gap. Never choose among ties or impute missing amounts."""
    metric = report["focus"]["metric"]
    if metric not in ("net", "units", "gross") or report["focus"]["order"] != "high":
        return [], True
    panels = {p["metric"]: p for p in report["panels"] if p["by"] == "item"}
    if not {"net", "gross", "returns", metric} <= panels.keys():
        return [], True
    ranks = ordered(panels[metric])
    if not ranks or len(winners(ranks)) != 1:
        return [], True
    name = ranks[0][0]
    rows = {key: {r[0]: r for r in p["rows"]} for key, p in panels.items()
            if key in ("net", "units", "gross", "returns")}
    if any(len(r) != panels[k]["groups"] or r.keys() != rows["net"].keys() for k, r in rows.items()):
        return [_GAP], False
    alternate = "net" if metric == "units" else "units"
    other = winners(ordered(panels[alternate])) if alternate in panels else []
    choices = [name]
    if len(other) == 1 and name != other[0]:
        choices.extend(other)
    notes = []
    thin = []
    with localcontext() as ctx:
        ctx.prec = 50
        for i, key in enumerate(choices):
            count = rows["net"][key][2]
            if any(r[key][2] != count or r[key][1] is None for r in rows.values()):
                return [_GAP], False
            g, r, n = (rows[k][key][1] for k in ("gross", "returns", "net"))
            gross, reversed_amount, net = map(Decimal, (g, r, n))
            if min(gross, reversed_amount) < 0 or gross - reversed_amount != net:
                return [_GAP], False
            if gross > 0:
                ratio = f"{reversed_amount * 100 / gross:.2f}%"
                en, zh = f"reversals / positive sales {ratio}", f"冲销占比 {ratio}"
            else:
                en, zh = "no positive base for a rate", "无正向销售额，冲销占比不可算"
            if "units" in rows:
                units = rows["units"][key][1]
                en, zh = f"{units} units, {en}", f"销量 {units}，{zh}"
            if count <= 2:
                thin.append((key, count))
            if not i:
                formula = amount("net", f"{g} − {r} = {n}", report["currency"])
                notes.append([f"Transaction check · {key}, positive sales less reversals = net. {formula}, {en}.",
                              f"交易核对 · {key}，正向销售额减冲销额得到净交易额。{formula}，{zh}。"])
            else:
                value = amount("net", n, report["currency"])
                label, cn = ("net leader", "净额领先") if alternate == "net" else ("volume leader", "销量领先")
                notes.append([f"Decision check · {key}, {label}, net {value}, {en}.",
                              f"决策对照 · {key} {cn}，净交易额 {value}，{zh}。"])
        if len(other) > 1:
            notes.append([f"Decision check · {len(other)} products tie on {alternate}. No single alternative.",
                          f"决策对照 · {'净交易额' if alternate == 'net' else '销量'}有 {len(other)} 款并列，不能指定唯一次选。"])
        if stress and len(ranks) > 1:
            # Additive measures by disjoint products. This hypothetical check
            # must not change the signed scope of the follow-up or its parent.
            remaining = winners(ranks[1:])
            title, cn = METRICS[metric]
            value = amount(metric, ranks[1][1], report["currency"])
            if len(remaining) == 1:
                en = f"{remaining[0]} would lead on {title} ({value})"
                zh = f"{remaining[0]} 的{cn}最高（{value}）"
            else:
                en = f"{len(remaining)} products would tie on {title} ({value})"
                zh = f"{len(remaining)} 款{cn}并列最高（{value}）"
            notes.append([f"Recheck · Excluding {name}, {en}. This check leaves the scope unchanged.",
                          f"复核 · 若暂不计入 {name}，{zh}。本轮范围保持不变。"])
        risk = ["", ""]
        if thin:
            risk = [", ".join(f"{key} has just {count} row(s)" for key, count in thin) +
                    ". Check for a one-off order or reversal. ",
                    "、".join(f"{key} 仅 {count} 行" for key, count in thin) + "。请核对一次性大单及冲销记录。"]
        if all(Decimal(row[1]) <= 0 for row in rows["net"].values()):
            risk = ["No positive net amounts. Reconcile reversals before restocking. ",
                    "当前范围内没有正净交易额，先核对冲销，暂缓补货。"]
        elif Decimal(rows["net"][name][1]) <= 0:
            risk[0] += "This leader has no positive net amount. Defer restocking. "
            risk[1] += "该款净交易额非正，暂缓补货。"
        if (stress and rows["net"][name][2] == 2
                and all(Decimal(rows[k][name][1]) > 0 for k in ("gross", "returns"))):
            risk[0] += "The leader has one positive line and one reversal. Verify the invoices before inferring repeat demand. "
            risk[1] += "该款只有 1 行正向交易和 1 行冲销，请核对单据，不能据此判断有持续需求。"
        if "profit" not in panels:
            risk[0] += "Profit is unverified. Check purchase and fulfilment costs before restocking."
            risk[1] += "未核实利润，补货前请补齐采购和履约成本。"
        if risk[0]:
            notes.append(["Risk check · " + risk[0], "风险核对 · " + risk[1]])
    return notes, True
