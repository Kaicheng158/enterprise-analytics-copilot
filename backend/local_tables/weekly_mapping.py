"""Local, read-only field suggestions. No sample data or trained customer vocabulary leaves the worker."""

from itertools import islice
import re
import unicodedata

from .reader import ExcelDate, MAX_COLS, MAX_SHEETS, catalog, check, tables

# The order matches the public weekly contract. Only the first vocabulary is
# eligible for direct suggestions. Examples in the second always need review.
_EXAMPLES = (
    ("recordid recordnumber rowid lineid 记录号 记录编号 记录id 行号 行编号 行id 明细编号 流水号",
     "id transactionid ordernumber orderid orderno 单号 订单号 订单编号 交易编号 序号"),
    ("date day salesdate businessdate businessday tradingdate recorddate 日期 营业日 营业日期 经营日 经营日期 销售日期 业务日期",
     "orderdate invoicedate shipdate settlementdate 订单日期 下单日期 发货日期 结算日期"),
    ("product productname productcode productid productsku item itemname itemcode itemid sku skuid skucode stockcode "
     "商品 商品名称 商品名 产品 产品名称 产品名 商品编号 商品编码 产品编码 货号 品名 商品id 产品id 商品sku",
     "description model 型号 规格"),
    ("quantity qty units unitssold unitsales salescount salesqty salesquantity shippedquantity shippedqty "
     "unitsshipped shippedunits salesvolume 数量 销量 发货量 发货件数 发货数量 出货量 出货数量 销售数量 销售件数 销售量 数量件 销量件",
     "count orders orderqty 订单量 订购数量"),
    ("salesamount discountedsales 销售额 销售金额 折后销售额 折后销售金额",
     "sales gmv revenue salesrevenue netsales netrevenue netamount grosssales grossrevenue turnover amount "
     "营业额 营收 营业收入 销售收入 净销售额 净收入 交易额 成交金额 实收金额 含税销售额 金额"),
    ("refundamount refunds refund settledrefunds settledrefundamount 退款 退款额 退款金额 已结算退款 已结算退款金额",
     "returns returnamount 退货 退货金额 退款合计"),
    ("netvariablecost netvariablecosts linenetvariablecost totalnetvariablecost 净变动成本 净可变成本 整行净变动成本 净变动成本合计",
     "cost costs totalcost linecost variablecost variablecosts totalvariablecost cogs 成本 总成本 变动成本 可变成本 成本金额 成本合计 "
     "unitcost costperunit unitvariablecost unitnetvariablecost netvariablecostperunit "
     "单件成本 单位成本 单件变动成本 单位变动成本 单件净变动成本 单位净变动成本"),
    ("currency currencycode ccy 币种 货币 货币代码 币别 结算币种", "unit 单位"),
    ("deadline restockdeadline replenishmentdeadline 补货截止时间 补货截止 补货截止日期 截止时间",
     "due duedate 截止日期 到期日"),
)

_DIRECT = {s: i for i, (names, _) in enumerate(_EXAMPLES) for s in names.split()}
_REVIEW = {s: i for i, (_, names) in enumerate(_EXAMPLES) for s in names.split()}
_NOT_TOTAL = re.compile(r"unit.*cost|cost.*unit|per(?:item|each|piece|product)|eachcost|costeach|"
                        r"单件|单位.*成本|单个成本|每件|每个|单价|件均|price|rate|percent|比例|率")
_QUANTITY = re.compile(r"units|qty|quantity|count|数量|件数|销量")
_NUMBER = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_DAY = re.compile(r"[0-9]{4}[-/][0-9]{1,2}[-/][0-9]{1,2}")
_REFERENCE = re.compile(r"^(?:instructions?|readme|notes?|summary|dashboard|answers?|说明|说明书|使用说明|汇总|汇总表|答案)$")


def _key(value):
    # Keep symbols such as % and $ distinct from a plain amount.
    return re.sub(r"[\s_()\-]+", "", unicodedata.normalize("NFKC", value).casefold())


def _grams(name):
    term = "^" + name + "$"
    return {term[i:i + n] for n in (2, 3) for i in range(len(term) - n + 1)}


# One-nearest-neighbour classifier over public bilingual header examples.
# Use Dice overlap of character n-grams, with a margin between *roles*.
# The thresholds limit hints only. No fuzzy match can select a source column.
_PROTOTYPES = [(_grams(name), role) for name, role in (_DIRECT | _REVIEW).items()]


def _hint(name):
    if name in _REVIEW:
        return _REVIEW[name]
    if not 3 <= len(name) <= 48 or _NOT_TOTAL.search(name) or "%" in name:
        return None
    grams = _grams(name)
    scores = [0.0] * len(_EXAMPLES)
    for other, role in _PROTOTYPES:
        similarity = 2 * len(grams & other) / (len(grams) + len(other))
        scores[role] = max(scores[role], similarity)
    first, second = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:2]
    if scores[first] < .58 or scores[first] - scores[second] < .08:
        return None
    if first in (4, 5, 6) and _QUANTITY.search(name):
        return None
    return first


def _shape(role, column, sample, excel):
    """Evidence can downgrade a name but can never invent a monetary role."""
    values = [row[column].strip() for _, row, _ in sample
              if column < len(row) and row[column].strip()]
    if any(column in formulas for _, _, formulas in sample):
        return False
    if not values:
        return True  # A present but blank column must still be checked for gaps.
    if role == 0:
        return len(set(values)) == len(values)
    if role == 1:
        return all(_DAY.fullmatch(v) or (excel and (isinstance(v, ExcelDate) or _NUMBER.fullmatch(v)))
                   for v in values)
    if role == 3:
        return all(not isinstance(v, ExcelDate) and re.fullmatch("[0-9]+", v) for v in values)
    if role in (4, 5, 6):
        return all(not isinstance(v, ExcelDate) and _NUMBER.fullmatch(v) for v in values)
    if role == 7:
        return all(re.fullmatch("[A-Z]{3}", v) for v in values)
    return role == 8 or not any(isinstance(v, ExcelDate) for v in values)


def _sheet(index, name, rows, excel):
    for number, titles, formulas in rows:
        if number > 20:
            break
        check(len(titles) <= MAX_COLS, "limit")
        if formulas or any(isinstance(v, ExcelDate) or len(v) > 64 for v in titles):
            continue
        keys = [_key(v) for v in titles]
        # Require literal anchors before classifying or returning any labels.
        # A fuzzy resemblance in a data row cannot make that row a header.
        roles = {_DIRECT.get(k, _REVIEW.get(k)) for k in keys} - {None}
        if len(roles) < 3 or len(roles & {1, 2, 3, 4}) < 2:
            continue
        sample = list(islice(rows, 32))
        if not any(any(v.strip() for v in row) for _, row, _ in sample):
            return None
        candidates = [[] for _ in _EXAMPLES]
        for j, key in enumerate(keys):
            role = _DIRECT[key] if key in _DIRECT else _hint(key)
            if role is not None:
                candidates[role].append(j)
        suggested, ambiguous = [None] * len(_EXAMPLES), []
        for role, matches in enumerate(candidates):
            if not matches:
                continue
            column = matches[0]
            if len(matches) == 1 and keys[column] in _DIRECT and _shape(role, column, sample, excel):
                suggested[role] = column
            else:
                ambiguous.append(role)
        score = len(roles) + 2 * sum(c is not None for c in suggested)
        product = suggested[2]
        if product is not None:
            values = [r[product] for _, r, _ in sample if product < len(r) and r[product].strip()]
            score += int(len(values) > len(set(values)))
        return dict(index=index, name=name, header=number, columns=titles, suggested=suggested,
                    ambiguous=ambiguous, candidates=candidates, score=score)
    return None


def discover(path):
    """The caller checks compressed/expanded size. Full validation runs on replay."""
    sheets = catalog(path)
    check(len(sheets) <= MAX_SHEETS, "limit")
    results = []
    for index, encoding, rows in tables(path, list(range(len(sheets))), lambda *_: None, preserve=True):
        check(encoding in ("utf-8-sig", "xlsx"))
        name = sheets[index][0]
        if len(sheets) > 1 and _REFERENCE.fullmatch(_key(name)):
            continue
        sheet = _sheet(index, name, rows, encoding == "xlsx")
        if sheet:
            results.append(sheet)
    check(results, "schema")
    results.sort(key=lambda s: -s["score"])
    return dict(sheets=results, selected=results[0]["index"] if len(results) == 1 else None)
