"""Calendar spans and reversible comparisons. No gaps are filled."""

import re
import calendar
from .reader import check

ALIASES = (
    "west|西|西部|西区|西部地区",
    "east|东|东部|东区|东部地区",
    "south|南|南部|南区|南部地区",
    "north|北|北部|北区|北部地区",
    "central|中部|中区",
    "united kingdom|uk|英国",
    "united states|usa|美国",
    "australia|澳大利亚|澳洲",
    "france|法国",
    "germany|德国",
    "china|中国",
    "canada|加拿大",
    "japan|日本",
    "india|印度",
    "italy|意大利",
    "spain|西班牙",
    "brazil|巴西",
    "mexico|墨西哥",
    "netherlands|荷兰",
    "singapore|新加坡",
    "california|加利福尼亚州|加州",
    "texas|德克萨斯州|得州",
    "new york|纽约州",
)


def names(key):
    yield key
    for line in ALIASES:
        options = line.split("|")
        if key in options:
            yield from (x for x in options if x != key and len(x) > 1)


PART = r"(?:q[1-4]|h[12]|第?[一二三四1-4]季度|[上下]半年)"
PERIOD = re.compile(
    r"(?<![0-9])(?:(?P<pre>"
    + PART
    + r")\s*(?:of\s*)?(?P<y1>[12]\d{3})|(?P<y2>[12]\d{3})(?:年)?(?:\s*[-/]?\s*(?P<part>"
    + PART
    + r")|(?:[-/]|(?<=年))(?P<m>1[012]|0?[1-9])月?)?)(?!\d)"
)
VS = r"(?<![a-z])(?:vs\.?|versus|compared (?:to|with))(?![a-z])|相比于|相较于|对比|比"


def seq(a, n):
    return [f"{i//12:04}-{i%12+1:02}" for i in range(a, a + n)]


def span(match):
    y = int(match["y1"] or match["y2"])
    part = match["part"] or match["pre"]
    if match["m"]:
        return seq(y * 12 + int(match["m"]) - 1, 1)
    if not part:
        return seq(y * 12, 12)
    if part in ("上半年", "下半年", "h1", "h2"):
        return seq(y * 12 + (6 if part in ("下半年", "h2") else 0), 6)
    q = re.search("[一二三四1-4]", part)[0].translate(str.maketrans("一二三四", "1234"))
    return seq(y * 12 + (int(q) - 1) * 3, 3)


def shift(period, offset):
    return seq(int(period[0][:4]) * 12 + int(period[0][5:]) - 1 + offset, len(period))


def compare(text, prior, months):
    for month, name in enumerate(calendar.month_name):
        if month:
            text = re.sub(
                r"\b(?:" + name.lower() + "|" + calendar.month_abbr[month].lower() + r")\s+(\d{4})\b",
                lambda m: f"{m[1]}-{month:02d}",
                text,
            )
    text = re.sub(r"(\d{4})年(\d{1,2})月比(\d{1,2})月", r"\1年\2月比\1年\3月", text)
    text = re.sub(r"(q[1-4])\s+vs\s+(q[1-4])\s+(\d{4})", r"\1 \3 vs \2 \3", text)
    quarter = bool(re.search(r"\bqoq\b|quarter[- ]over[- ]quarter", text))
    monthly = bool(re.search(r"\bmom\b|month[- ]over[- ]month", text))
    text, yoy = re.subn(r"同比|较去年同期|\byoy\b|\byear[- ]over[- ]year\b", " ", text)
    text, prev = re.subn(
        r"环比|\bmom\b|\bqoq\b|\b(?:month|quarter)[- ]over[- ](?:month|quarter)\b", " ", text
    )
    parts = list(PERIOD.finditer(text))
    vs = len(parts) == 2 and re.fullmatch(
        r"\s*(?:" + VS + r")\s*", text[parts[0].end() : parts[1].start()]
    )
    special = any(m["part"] or m["pre"] for m in parts)
    if not (yoy or prev or vs or special):
        return None
    check(
        len(parts) <= 2 and yoy + prev <= 1 and (len(parts) < 2 or vs and not (yoy or prev)), "clarify"
    )
    if vs:
        text = text[: parts[0].start()] + " " + text[parts[1].end() :]
    else:
        text = PERIOD.sub(" ", text)
    current = span(parts[0]) if parts else prior.get("target") or prior.get("months") or []
    if not parts and (not current or len(current) > 12):
        check(months, "clarify")
        current = months[-1:]
    check(current and current == shift(current, 0), "clarify")
    check((not quarter or len(current) == 3) and (not monthly or len(current) == 1), "clarify")
    before = (
        span(parts[1]) if vs else shift(current, -12 if yoy else -len(current)) if yoy or prev else []
    )
    check((not before or len(before) == len(current)) and not set(current) & set(before), "clarify")
    check(set(before + current) <= set(months), "clarify")
    return text, before, current
