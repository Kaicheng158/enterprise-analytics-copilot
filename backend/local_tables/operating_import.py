"""Read-only diagnostics on a confirmed raw revision. No network, model or persistent results."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import resource
import signal
import sys

from . import operating
from .reader import MAX_BYTES, MAX_COLS, MAX_ROWS, MAX_SHEETS, ExcelDate, Stop, catalog, check, tables
from .weekly import calendar, cents, column_name
from .operating_detail import evaluate_detail
from .operating_sales import evaluate_sales, sale_day, slash_days
from .weekly_mapping import _key, _EXAMPLES

CONTRACT = "operating-file-v2"
MAX_OUTPUT = 4 * 1024**2
ROLLING_OUTPUT = 68 * 1024**2  # Internal only, incl. 3M keyed 16-byte ID tokens in Base64.
MAX_INPUT = MAX_BYTES
ROLES = {
    "products": ("day", "sku", "qty", "sales", "refund", "cost", "currency", "id"),
    "customers": ("customer", "day", "valid", "id"),
    "stock": ("lot", "sku", "received", "asof", "onhand", "unit", "shipped", "currency"),
    "invoices": ("invoice", "due", "amount", "paid", "credit", "disputed", "currency"),
}
ALIASES = {field: names for field, (names, _) in zip(ROLES["products"][:7], _EXAMPLES[1:])}
ALIASES.update(
    price="unitprice sellingprice productprice 成交单价 商品单价 单价",
    id=_EXAMPLES[0][0], customer="customerid customerkey customeraccount clientid buyerid 客户id 客户编号 客户编码 买家编号",
    valid="valid isvalid validpurchase isvalidpurchase 有效购买 是否有效 是否有效购买 有效订单",
    lot="lot lotid batch batchid 批号 批次 批次号 库存批次",
    received="received receiveddate receivedat receiptdate stockindate 入库日期 入库日",
    asof="asof asofdate snapshotdate stockdate 库存日期 盘点日 截止日期 快照日期",
    onhand="onhand available availableqty availableunits sellable 可售 可售库存 可售数量 库存量",
    unit="unitcost costperunit 单位成本 单件成本 库存单价",
    shipped="shipped shipped14d shippedunits14d shippedlast14days 近14天出库 近14天出库量 两周出库量",
    invoice="invoice invoiceid invoiceno invoicenumber 发票号 发票编号 账单编号",
    due="duedate due maturitydate 到期日 到期日期 应收日期",
    amount="invoiceamount invoicetotal billedamount 发票金额 应收原额 原始应收",
    paid="paid paidamount appliedpayments receipts allocatedreceipts receivedamount 已核销收款 累计收款 已收金额",
    credit="credit credits creditamount appliedcredits 贷项 已核销贷项 贷项金额",
    disputed="disputed indispute isdisputed 争议 争议中 是否争议 是否有争议",
)
ALIASES["day"] += " invoicedate purchasedate 购买日期 购买日 交易日期"
REVIEW = dict(price="price 价格", sales="gmv revenue sales 营收 成交金额 金额", cost="cost totalcost variablecost 成本 总成本 变动成本",
              paid="paidtotal 收款", shipped="出库量 shipments", day="orderdate 订单日期")
# Do not suggest aggregation on an unverified basis or guess missing values.
OPTIONAL = {"id", "currency", "cost", "refund"}
DATES = {"day", "received", "asof", "due"}
IDS = {"sku", "lot", "invoice", "customer", "id"}
BOOL = {"valid", "disputed"}
UNITS = {"onhand", "shipped", "qty"}
KEYS = {"products": {"day","sku","qty"}, "customers":{"customer","day"},
        "stock":{"lot","onhand"}, "invoices":{"invoice","amount"}}


def options_for(index, sheet, number, row):
    names = [_key(v) for v in row]
    candidates = []
    for kind, roles in ROLES.items():
        mapping, uncertain = {}, []
        for role in roles + (("price",) if kind == "products" else ()):
            if role == "price" and "sales" in mapping:
                continue
            auto, manual = ALIASES[role].split(), REVIEW.get(role, "").split()
            matches = [i for i, name in enumerate(names) if name in auto or name in manual]
            if not matches:
                continue
            mapping[role] = matches
            if len(matches) != 1 or names[matches[0]] not in auto:
                uncertain.append(role)
        if not KEYS[kind].issubset(mapping):
            continue
        missing = [role for role in roles if role not in mapping and role not in OPTIONAL]
        transactions = "price" in mapping
        if transactions:
            missing.remove("sales")
            for field in ("cost", "refund"):
                mapping.pop(field, None)
                if field in uncertain:
                    uncertain.remove(field)
        candidates.append(dict(kind=kind, transactions=transactions, sheet=index, title=sheet, header=number, columns=mapping,
                               labels={str(i):row[i] for indexes in mapping.values() for i in indexes},
                               uncertain=uncertain, missing=missing))
    return candidates


def as_date(value, excel):
    raw = value.strip()
    if re.fullmatch(r"\d{4}/\d{1,2}/\d{1,2}", raw):
        y, m, d = raw.split("/")
        raw = f"{y}-{int(m):02d}-{int(d):02d}"
    return calendar(raw, excel)


def readable(rows):
    # A spreadsheet error in an unrelated tab is not a workbook format error.
    # Never reuse partial rows for calculation, which always replays strictly.
    try:
        yield from rows
    except Stop as exc:
        if str(exc) != "missing":
            raise


def suggest(found, records, excel):
    # Collect only min/max and a single unambiguous currency per candidate.
    scan = []
    for opt in found:
        for role in ("currency", {"products":"day", "stock":"asof"}.get(opt["kind"])):
            match = opt["columns"].get(role, [])
            if len(match) == 1 and role not in opt["uncertain"]:
                scan.append((opt, role, match[0]))
    if not scan:
        return
    # At most one transaction candidate per sheet. Keep only two possible
    # ranges until the entire column establishes one consistent convention.
    slash_opt = None
    bounds = {"mdy": ("z", ""), "dmy": ("z", "")}
    for number, row, cached in records:
        check(number <= MAX_ROWS + found[0]["header"] and len(row) <= MAX_COLS, "limit")
        for opt, role, col in scan:
            if col in cached or col >= len(row):
                continue
            value = row[col].strip()
            if role == "currency":
                if re.fullmatch("[A-Z]{3}", value):
                    if "currency" not in opt:
                        opt["currency"] = value
                    elif opt["currency"] != value:
                        opt["currency"] = None
                continue
            if opt["transactions"] and len(value) <= 80:
                dates = slash_days(value)
                if dates is not None:
                    slash_opt = opt
                    for order, (low, high) in list(bounds.items()):
                        if order not in dates:
                            del bounds[order]
                        else:
                            stamp = dates[order].isoformat()
                            bounds[order] = min(low, stamp), max(high, stamp)
                    continue
            try:
                d = (sale_day(value, excel) if opt["transactions"] else as_date(value, excel)).isoformat()
            except (ValueError, Stop, OverflowError):
                continue
            if d < opt.get("from", "z"):
                opt["from"] = d
            if d > opt.get("through", ""):
                opt["through"] = d
    if slash_opt is not None:
        if len(bounds) != 1:
            slash_opt.update(dateOrder="unresolved", through=None)
            slash_opt["from"] = None
        else:
            order, (low, high) = next(iter(bounds.items()))
            slash_opt["dateOrder"] = order
            slash_opt["from"] = min(low, slash_opt.get("from", "z"))
            slash_opt["through"] = max(high, slash_opt.get("through", ""))


def inspect(path, *, headers_only=False):
    sheets = catalog(path)
    check(len(sheets) <= MAX_SHEETS, "limit")
    candidates = []
    for i, enc, rows in tables(path, list(range(len(sheets))), lambda *_: None):
        check(enc in ("utf-8-sig", "xlsx"), "format")
        rows = readable(rows)
        for number, row, formulas in rows:
            if number > 20:
                break
            if formulas or len(row)>MAX_COLS or any(isinstance(v, ExcelDate) or len(v)>80 for v in row):
                continue
            found = options_for(i, sheets[i][0], number, row)
            if not found:
                continue
            if not headers_only:
                suggest(found, rows, enc == "xlsx")
            for opt in found:
                for field in ("from", "through", "currency"):
                    opt.setdefault(field, None)
            candidates.extend(found)
            break
    return dict(options=candidates, sheets=len(sheets))


def parse(role, value, excel):
    v = value.strip()
    if role in DATES:
        return as_date(v, excel).isoformat()
    check(not isinstance(v, ExcelDate), "date_measure")
    if role in IDS:
        return operating.key(v)
    if role in BOOL:
        flag = v.casefold()
        check(flag in ("true","false","1","0","yes","no","是","否"), "flag")
        return flag in ("true","1","yes","是")
    if role == "currency":
        check(re.fullmatch("[A-Z]{3}",v), "currency")
        return v
    if role in UNITS:
        check(re.fullmatch("[0-9]{1,8}",v), "units")
        return int(v)
    if role in ("refund", "cost") and not v:
        return None
    check(v, "missing")
    return operating.amount(cents(v))


def evaluate(kind, rows, settings):
    end = settings["through"]
    operating.day(end)
    if kind=="customers":
        check(all(r["day"]<=end for r in rows), "period")
        source = {"purchases":rows, "from":min(r["day"] for r in rows)}
        result = operating.customers(source,settings,end=end)
        refs = defaultdict(list)
        for r in rows:
            refs[r["customer"]].append(r["row"])
        for r in result:
            r.update(rows=refs[r["customer"]])
        return result
    if kind=="stock":
        data = operating.stock({"lots": [dict(r,id=r["lot"]) for r in rows]},settings,end=end)
    else:
        invoices = [dict(r,id=r["invoice"]) for r in rows]
        allocations = [dict(id=str(i)+field, invoice=r["invoice"], day=end, kind=label, amount=r[field])
                       for i,r in enumerate(rows) for field,label in (("paid","receipt"),("credit","credit"))]
        data = operating.balances({"invoices":invoices,"allocations":allocations},end=end)
    for item, row in zip(data,rows,strict=True):
        # The UI formats cents by dividing by 100 in a binary64 number.
        check(item.get("tied") is None or item["tied"] < 2**52, "limit")
        item.update(rows=[row["row"]])
    return data


def validate(chosen, options):
    check(type(chosen) is dict and 0 < len(chosen)<=4, "confirm")
    for kind, item in chosen.items():
        check(type(item) is dict and set(item)=={"sheet","mapping"} and type(item["sheet"]) is int, "confirm")
        opt = next((o for o in options if o["sheet"]==item["sheet"] and o["kind"]==kind), None)
        check(opt and not opt["missing"],"confirm")
        mapping = item["mapping"]
        check(type(mapping) is dict and mapping.keys()==opt["columns"].keys(), "confirm")
        check(all(type(v) is int and v in opt["columns"][k] for k,v in mapping.items())
              and len(set(mapping.values()))==len(mapping), "confirm")
        yield kind, opt, mapping


def calculate(path, choices, options, *, rolling=None):
    check(type(choices) is dict and set(choices)-{"period"}=={"through","currency","basis","age","cycle","confirmed","chosen"}
          and choices["confirmed"] is True and choices["basis"] in ("gross","net")
          and choices.get("period","pair") in ("pair","recent","single")
          and type(choices["currency"]) is str and re.fullmatch("[A-Z]{3}",choices["currency"]), "confirm")
    operating.rules(dict(operating.DEFAULT, age=choices["age"], cycle=choices["cycle"]))
    operating.day(choices["through"])
    snapshot = {}
    if rolling is not None:
        check(type(choices["chosen"]) is dict and set(choices["chosen"]) == {"products"}, "confirm")
    result = {k:[] for k in ROLES}
    missing, gaps, evidence, summary = [], [], {}, {}
    total = gap_count = 0
    reversals = []
    for kind, opt, mapping in validate(choices["chosen"], options):
        part = dict(sheet=opt["title"], header=opt["header"], columns=[
            column_name(j)+" · "+opt["labels"][str(j)] for j in mapping.values()], rows=[])
        evidence[kind] = part
        if kind == "products":
            check(not opt["transactions"] or choices["basis"] == "net", "confirm")
            items, issues, stats = evaluate_sales(path, opt, mapping, choices, part, rolling=rolling, snapshot=snapshot)
        else:
            items, issues, stats = evaluate_detail(path, kind, opt, mapping, choices, part)
        result[kind] = items
        gaps.extend(issues)
        summary[kind] = stats
        total += stats["total"]
        gap_count += stats["gapCount"]
        if stats["missing"]:
            missing.append(kind)
        if kind == "products" and stats["transactions"]:
            reversals = [["reversal", p["sku"], p["refunds"], p["week"]]
                         for p in items if p["leader"] and p["refunds"]]
    report = operating.prioritize(result,missing)
    if reversals:
        findings = report["findings"] + reversals
        findings.sort(key=lambda f: (f[0] != "loss", -(f[2] or 0), f[1]))
        report["findings"] = findings[:3]
    report.update(summary=summary, total=total, state="review" if total else "incomplete" if missing else "clear")
    outcome = dict(report=report,gaps=gaps[:12],gapCount=gap_count,evidence=evidence,contract=CONTRACT)
    if snapshot:
        outcome["rolling"] = snapshot
    return outcome


def read(path,digest,choices, *, rolling=None):
    check(rolling is None or choices is not None, "confirm")
    check(0 < path.stat().st_size <= MAX_INPUT,"limit")
    with path.open("rb") as stream:
        check(hashlib.file_digest(stream,"sha256").hexdigest()==digest,"changed")
    info = inspect(path, headers_only=choices is not None)
    return info if choices is None else calculate(path,choices,info["options"],rolling=rolling)


if __name__=="__main__":
    resource.setrlimit(resource.RLIMIT_CPU,(800,800))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    if sys.platform!="darwin":
        resource.setrlimit(resource.RLIMIT_AS,(768*1024**2,768*1024**2))
    signal.alarm(960)
    try:
        answer = read(Path(sys.argv[1]),**json.load(sys.stdin))
        # ASCII avoids widening the whole token index when a SKU contains
        # non-ASCII text. Public responses retain their original output cap.
        internal = "rolling" in answer
        payload = json.dumps(answer,ensure_ascii=internal,separators=(",",":"),allow_nan=False).encode()
        check(len(payload) <= (ROLLING_OUTPUT if internal else MAX_OUTPUT), "limit")
        sys.stdout.buffer.write(payload)
    except MemoryError:
        sys.exit(5)
    except Stop as exc:
        print(json.dumps(dict(error=str(exc) if str(exc) in ("limit","changed","confirm") else "format")))
    except Exception:
        print('{"error":"format"}')
