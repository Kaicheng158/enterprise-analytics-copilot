"""Local evidence boundaries shared by the Studio and specialist routes."""

import re
import unicodedata

from .reader import check

# Bound full product comparisons and all-tied evidence independently of display size.
MAX_ITEM_GROUPS = 200
COST_METRICS = {"cost", "unit_cost", "profit", "margin_pct"}


_CONTRIBUTION = re.compile(
    r"退款|退货|销退|扣退|冲销后|"
    r"净(?:销售|销量|销额|收入|营收|营业额|利润|贡献)|"
    r"(?:销售(?:额|收入|金额)?|收入|营收|利润)净额|贡献额|贡献毛利|边际贡献|"
    r"\b(?:refund(?:ed|s|ing)?|net[\s-]+(?:profits?|sales|revenue|contributions?)|"
    r"contribution[\s-]+(?:margins?|amounts?|profits?)|"
    r"(?:after|post|less|minus|net of)[\s-]+(?:all |any )?(?:returns?|reversals?))\b",
    re.I,
)


def check_basis(result, text):
    """Withhold unsupported net measures and unallocated order cost estimates.

    Leave ordinary contribution-to-growth questions and the distinct reversal
    metrics in transaction data available to their own tools.
    """
    # Ignore spaces within Chinese metric names without joining English words.
    normalized = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", unicodedata.normalize("NFKC", text))
    if _CONTRIBUTION.search(normalized):
        pricing = (result.get("issues", {}).get("refund_basis")
                   or any("list" in source.get("fields", {}) for source in result.get("sources", ()))
                   or any(p.get("metric") == "profit" and p["by"] == "item" for p in result["panels"]))
        check(not pricing, "refund_basis")
    # Surface the mapping action even on the local path. A volume-only
    # question remains valid, including one explicitly setting costs aside.
    issue = cost_blocker(result)
    if issue in ("order_fee_basis", "order_grain"):
        charge = re.search(r"利润|毛利|盈利|成本|手续费|\b(?:profits?|margin|costs?|fees?)\b", normalized, re.I)
        demand = re.search(r"销量|件数|销售量|数量|\b(?:units?|quantity|volume)\b", normalized, re.I)
        check(not charge or demand, issue)


def oversized_items(result):
    return any(p["by"] == "item" and p.get("groups", 0) > MAX_ITEM_GROUPS for p in result["panels"])


def candidate_panels(result):
    """Rejoin private rows omitted from bounded item previews. Never fill missing values."""
    tails = result.get("item_tail", {})
    for panel in result["panels"]:
        tail = tails.get(panel.get("metric")) if panel["by"] == "item" else None
        yield dict(panel, rows=panel["rows"] + tail) if tail else panel


def cost_blocker(result):
    issues = result.get("issues", {})
    return next((key for key in ("order_fee_basis", "order_grain", "incomplete_cost") if issues.get(key)), None)


def complete_metrics(result):
    """Do not let specialist tools rank a cost-complete subset as the entire store.

    The engine keeps valid per-item amounts for audit, but no cost-dependent
    panel, timeline or year-on-year bridge is fit for a global comparison.
    """
    if not cost_blocker(result):
        return result

    def available(panel):
        metric = panel["metric"]
        return (metric not in COST_METRICS and not metric.startswith("expense_")
                and panel["by"] != "bridge")

    return dict(result, panels=[p for p in result["panels"] if available(p)],
                series=[p for p in result.get("series", []) if available(p)])


def limits_for(result, by, scope=None):
    """Short, reusable restrictions for the report lead, recommendation and slide."""
    notes = []
    prep = result.get("preparation") or {}
    if prep.get("excluded"):
        quality = prep["quality"]
        missing = quality["incomplete"] if "incomplete" in prep["excluded"] else 0
        duplicates = quality["duplicates"] if "duplicates" in prep["excluded"] else 0
        total = quality["total"]
        kept = total - missing - duplicates
        notes.append([f"Import kept {kept}/{total} rows. Excluded {missing} incomplete and "
                      f"{duplicates} duplicate rows. Rankings cover retained rows only and may change.",
                      f"导入保留 {kept}/{total} 行，排除缺失行 {missing}、重复行 {duplicates}。"
                      "仅在保留行内排名，补回数据后排名可能变化。"])
    if scope:
        notes.append([f"Filtered comparison only ({scope[0]}, {result['rows']} rows).",
                      f"仅比较筛选范围（{scope[1]}，{result['rows']} 行）。"])
    issues = result["issues"]
    if issues.get("order_fee_basis"):
        notes.append(["Profit withheld. Confirm a single fee per order before using OrderFee.",
                      "订单手续费口径待核，暂不计算利润。确认每单仅一行且费用只计一次后，改用 OrderFee。"])
    if issues.get("order_grain"):
        notes.append(["Profit withheld. Verify order IDs and allocate fees before comparing costs.",
                      "订单编号缺失或重复，暂不计算利润。请核对编号并先分摊每笔订单费用。"])
    if issues.get("incomplete_cost"):
        notes.append(["Missing costs. Verify affected items before comparing profit.",
                      "部分商品缺成本，相关利润待核。请补齐成本后再比较利润。"])
    if issues.get("refund_basis"):
        notes.append(["Sales and estimated profit exclude refund adjustments. Verify settlement and recoveries.",
                      "销售额和推算利润未扣退款。请核对结算与成本回收，再评估投入。"])
    if by == "item" and result.get("item_dates_aligned") is False:
        notes.append(["Selling dates differ or are unknown. Match coverage first. A missing day is not zero.",
                      "商品记录日期不同或未知。请先核对在售日期与覆盖范围，缺日不能视作零销量。"])
    return notes
