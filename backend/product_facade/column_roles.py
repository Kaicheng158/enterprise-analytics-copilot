"""Closed suggestions for user confirmation."""
import re

ALIASES = {
    "date": ("month", "date", "period", "日期", "月份", "归属月"),
    "region": ("region", "地区", "区域"),
    "revenue": ("revenue", "sales", "销售额", "营收"),
    "order_id": ("order_id", "order_no", "订单号", "订单编号"),
    "due": ("due", "amount_due", "应结金额"),
    "paid": ("paid", "amount_paid", "实付金额"),
}


def suggest(header):
    name = header.casefold().strip()
    match = re.fullmatch(r"(.+?)(?:[ _-]| *[(（])(usd|cny|eur)[)）]?", name)
    stem = match[1] if match else name
    role = next((key for key, names in ALIASES.items() if stem in names), "")
    return role, match[2].upper() if match else ""
