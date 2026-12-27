"""Read-only diagnostics on a confirmed raw revision. No network, model or persistent results."""
from collections import defaultdict
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import re
import resource
import signal
import sys
from zipfile import ZipFile

from . import operating
from .reader import ExcelDate, Stop, catalog, check, tables
from .weekly import calendar, cents, column_name
from .weekly_mapping import _key, _EXAMPLES

CONTRACT = "operating-file-v1"
MAX_OUTPUT = 4 * 1024**2
MAX_INPUT = 8 * 1024**2
ROLES = {
    "products": ("day", "sku", "qty", "sales", "refund", "cost", "currency", "id"),
    "customers": ("customer", "day", "valid", "id"),
    "stock": ("lot", "sku", "received", "asof", "onhand", "unit", "shipped", "currency"),
    "invoices": ("invoice", "due", "amount", "paid", "credit", "disputed", "currency"),
}
ALIASES = {field: names for field, (names, _) in zip(ROLES["products"][:7], _EXAMPLES[1:])}
ALIASES.update(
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
ALIASES["day"] += " purchasedate 购买日期 购买日"
REVIEW = dict(sales="gmv revenue sales 营收 成交金额 金额", cost="cost totalcost variablecost 成本 总成本 变动成本",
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
        for role in roles:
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
        candidates.append(dict(kind=kind, sheet=index, title=sheet, header=number, columns=mapping,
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


def inspect(path):
    sheets = catalog(path)
    check(len(sheets) <= 8, "limit")
    candidates = []
    for i, enc, rows in tables(path, list(range(len(sheets))), lambda *_: None):
        check(enc in ("utf-8-sig", "xlsx"), "format")
        rows = readable(rows)
        for number, row, formulas in rows:
            if number > 20:
                break
            if formulas or len(row)>64 or any(isinstance(v, ExcelDate) or len(v)>80 for v in row):
                continue
            found = options_for(i, sheets[i][0], number, row)
            if not found:
                continue
            # Suggest scope from explicitly named sales / snapshot columns only.
            dates, money = set(), set()
            for n, cells, cached in rows:
                check(n <= 2020, "limit")
                for opt in found:
                    for role in ("currency", "asof" if opt["kind"] == "stock" else "day" if opt["kind"] == "products" else ""):
                        match = opt["columns"].get(role, [])
                        if len(match)!=1 or role in opt["uncertain"] or match[0] in cached or match[0]>=len(cells):
                            continue
                        value = cells[match[0]].strip()
                        if role == "currency":
                            if re.fullmatch("[A-Z]{3}", value):
                                money.add(value)
                        else:
                            try:
                                dates.add(as_date(value, enc=="xlsx"))
                            except (ValueError, Stop, OverflowError):
                                pass
            for opt in found:
                opt.update(currency=next(iter(money)) if len(money)==1 else None,
                           through=max(dates).isoformat() if dates else None)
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


def product_rows(rows, close, basis):
    start = close - timedelta(days=13)
    check(start.weekday()==0, "period")
    seen, groups = set(), defaultdict(list)
    for row in rows:
        date = operating.day(row["day"])
        key = row["sku"], date
        check(key not in seen, "duplicate")
        check(start <= date <= close, "period")
        seen.add(key)
        groups[row["sku"]].append(row)
    check(0 < len(groups) <= 100 and all(len(rs)==14 for rs in groups.values()), "coverage")
    result = []
    for i in (0, 7):
        week = start + timedelta(days=i)
        current = []
        for sku, data in groups.items():
            part = [r for r in data if 0 <= (operating.day(r["day"])-week).days < 7]
            def total(k):
                return None if any(r.get(k) is None for r in part) else sum(r[k] for r in part)
            sales, refund, cost = total("sales"), total("refund"), total("cost")
            deducted = refund if basis=="gross" else 0
            value = None if cost is None or deducted is None else sales-deducted-cost
            current.append(dict(week=week.isoformat(), sku=sku, qty=total("qty"), sales=sales, refunds=refund,
                                cost=cost, contribution=value, rows=[r["row"] for r in part]))
        peak = max(r["qty"] for r in current)
        for r in current:
            r.update(leader=r["qty"]==peak and peak>0)
        result.extend(sorted(current,key=lambda r:(-r["qty"], r["sku"])))
    return result


def evaluate(kind, rows, settings):
    end = settings["through"]
    close = operating.day(end)
    if kind=="products":
        return product_rows(rows, close, settings["basis"])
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


def calculate(path, choices, options):
    check(type(choices) is dict and set(choices)=={"through","currency","basis","age","cycle","confirmed","chosen"}
          and choices["confirmed"] is True and choices["basis"] in ("gross","net")
          and type(choices["currency"]) is str and re.fullmatch("[A-Z]{3}",choices["currency"]), "confirm")
    operating.rules(dict(operating.DEFAULT, age=choices["age"], cycle=choices["cycle"]))
    operating.day(choices["through"])
    result = {k:[] for k in ROLES}
    missing, gaps, evidence = [], [], {}
    for kind, opt, mapping in validate(choices["chosen"], options):
        location, raw, data, ids = "", [], [], set()
        index = opt["sheet"]
        part = dict(sheet=opt["title"], header=opt["header"], columns=[
            column_name(j)+" · "+opt["labels"][str(j)] for j in mapping.values()], rows=raw)
        evidence[kind] = part
        try:
            strict = {i for role,i in mapping.items() if role not in BOOL}
            for _, enc, records in tables(path,[index],lambda *_:None,preserve=True,reject_booleans=strict):
                for number,row,formulas in records:
                    if number<=opt["header"] or not any(c.strip() for c in row):
                        continue
                    check(len(data)<2000 and len(row)<=64,"limit")
                    entry = {"row":number}
                    values = []
                    for role,col in mapping.items():
                        location = column_name(col)+str(number)
                        check(col not in formulas, "formula")
                        literal = row[col] if col<len(row) else ""
                        check(len(literal)<=80,"limit")
                        values.append(literal)
                        entry[role]=parse(role,literal,enc=="xlsx")
                        if role=="currency":
                            check(entry[role]==choices["currency"],"currency")
                        if entry[role] is None and (role=="cost" or choices["basis"]=="gross"):
                            gaps.append([kind,location,"missing"])
                    location = str(number)
                    if "id" in entry:
                        check(entry["id"] not in ids,"duplicate")
                        ids.add(entry["id"])
                    else:
                        entry["id"]=str(number)
                    data.append(entry)
                    raw.append([number,*values])
            check(data, "empty")
            location = ""
            result[kind] = evaluate(kind,data,choices)
            if any(r.get("state")=="unknown" or ("contribution" in r and r["contribution"] is None)
                   for r in result[kind]):
                missing.append(kind)
                gaps.append([kind,"","coverage" if kind=="customers" else "missing"])
        except (ValueError, Stop, OverflowError, KeyError, TypeError) as exc:
            missing.append(kind)
            code = str(exc) if isinstance(exc,Stop) else "reconcile"
            gaps.append([kind, "" if code=="boolean" else location,code])
            part["rows"] = []  # no partial source or partial totals on a failed check
    report = operating.prioritize(result,missing)
    return dict(report=report,gaps=gaps[:12],gapCount=len(gaps),evidence=evidence,contract=CONTRACT)


def read(path,digest,choices):
    check(0 < path.stat().st_size <= MAX_INPUT,"limit")
    with path.open("rb") as stream:
        check(hashlib.file_digest(stream,"sha256").hexdigest()==digest,"changed")
    if path.suffix==".xlsx":
        with ZipFile(path) as z:
            check(sum(i.file_size for i in z.infolist())<=48*1024**2,"limit")
    info = inspect(path)
    return info if choices is None else calculate(path,choices,info["options"])


if __name__=="__main__":
    resource.setrlimit(resource.RLIMIT_CPU,(20,20))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    if sys.platform!="darwin":
        resource.setrlimit(resource.RLIMIT_AS,(512*1024**2,512*1024**2))
    signal.alarm(25)
    try:
        answer = read(Path(sys.argv[1]),**json.load(sys.stdin))
        payload = json.dumps(answer,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
        check(len(payload)<=MAX_OUTPUT,"limit")
        sys.stdout.buffer.write(payload)
    except MemoryError:
        sys.exit(5)
    except Stop as exc:
        print(json.dumps(dict(error=str(exc) if str(exc) in ("limit","changed","confirm") else "format")))
    except Exception:
        print('{"error":"format"}')
