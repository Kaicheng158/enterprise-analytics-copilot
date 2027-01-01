"""Reconcile scoped, full-population evidence before the report is windowed."""
from decimal import Decimal, localcontext

from .live_evidence import METRICS, amount, ordered, winners

_GAP = ["Risk check · Figures do not reconcile. Match product rows and verify rounding before deciding.",
        "风险核对 · 同款的行数或金额无法对齐，请核对筛选范围与金额精度，暂缓判断。"]


def _reconciled(rows, panels):
    """Use the entire retained population. A corrupt tail invalidates the check."""
    totals = {k: Decimal(0) for k in rows}
    for key, row in rows["net"].items():
        if any(r[key][2] != row[2] or r[key][1] is None for r in rows.values()):
            return False
        values = {k: Decimal(r[key][1]) for k, r in rows.items()}
        if (min(values["gross"], values["returns"], values.get("units", 0)) < 0
                or values["gross"] - values["returns"] != values["net"]):
            return False
        for k, v in values.items():
            totals[k] += v
    return all(panels[k].get("value") is not None and Decimal(panels[k]["value"]) == v
               for k, v in totals.items())


def _concentration(rows, panels, currency):
    """Reversals here are signed transaction lines, not verified refunds."""
    total = Decimal(panels["returns"]["value"])
    if total <= 0 or len(rows["net"]) < 2:
        return []
    largest = max(Decimal(r[1]) for r in rows["returns"].values())
    names = [name for name, r in rows["returns"].items() if Decimal(r[1]) == largest]
    if len(names) > 1:
        return [[f"Risk check · {len(names)} products tie for largest reversal amount "
                 f"({amount('returns', str(largest), currency)} each). Check their invoices together.",
                 f"风险核对 · {len(names)} 款商品冲销额并列最高，每款 {amount('returns', str(largest), currency)}。"
                 "请一并核对原始单据。"]]
    name, = names
    share = f"{largest * 100 / total:.2f}%"
    large = amount("returns", str(largest), currency)
    base = amount("returns", str(total), currency)
    full = Decimal(panels["net"]["value"])
    remainder = full - Decimal(rows["net"][name][1])
    before, after = (amount("net", str(v), currency) for v in (full, remainder))
    return [[f"Risk check · {name} accounts for {large} of {base} in reversals ({share}). "
             f"Net is {before}, or {after} without all lines for this product. "
             "This is a sensitivity check only. Verify the original entries and dates.",
             f"风险核对 · {name} 的冲销额为 {large}，占全部冲销额 {base} 的 {share}。"
             f"当前净交易额为 {before}，假设去掉该商品的全部记录则为 {after}。"
             "仅作敏感性对照，未更改筛选。请核对原单及冲销日期。"]]


def _tradeoff(rows, panels, currency):
    if "units" not in rows:
        return []
    demand, net = (winners(ordered(panels[k])) for k in ("units", "net"))
    if len(demand) != 1 or len(net) != 1 or demand == net:
        return []
    a, b = demand[0], net[0]
    units = Decimal(rows["units"][a][1]) - Decimal(rows["units"][b][1])
    gap = amount("net", str(Decimal(rows["net"][b][1]) - Decimal(rows["net"][a][1])), currency)
    return [[f"Trade-off · Compared with {b}, {a} sold {units} more units but recorded {gap} less net. "
             "Check selling prices and reversals over comparable periods before choosing.",
             f"目标冲突 · 与 {b} 相比，{a} 销量多 {units}，净交易额少 {gap}。"
             "请先对照同期成交价和冲销记录，再决定优先考虑哪款。"]]


def inspect(report, *, stress):
    """Return extra checks or a gap. Never choose among ties or impute missing amounts."""
    metric = report["focus"]["metric"]
    if metric not in ("net", "units", "gross") or report["focus"]["order"] != "high":
        return [], True
    panels = {p["metric"]: p for p in report["panels"] if p["by"] == "item"}
    if not {"net", "gross", "returns", metric} <= panels.keys():
        return [], True
    rows = {key: {r[0]: r for r in p["rows"]} for key, p in panels.items()
            if key in ("net", "units", "gross", "returns")}
    if any(len(r) != panels[k]["groups"] or r.keys() != rows["net"].keys() for k, r in rows.items()):
        return [_GAP], False
    with localcontext() as ctx:
        ctx.prec = 50
        if not _reconciled(rows, panels):
            return [_GAP], False
        population = _concentration(rows, panels, report["currency"]) + _tradeoff(rows, panels, report["currency"])
    ranks = ordered(panels[metric])
    if not ranks or len(winners(ranks)) != 1:
        return population, True
    name = ranks[0][0]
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
            g, r, n = (rows[k][key][1] for k in ("gross", "returns", "net"))
            gross, reversed_amount = map(Decimal, (g, r))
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
        notes.extend(population)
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
