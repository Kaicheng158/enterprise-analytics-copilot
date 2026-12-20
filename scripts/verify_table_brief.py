"""B7. New synthetic briefs through the persistent local browser and export controls."""

from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from scripts.verify_table_workspace import Account, isolated, running, chrome


def workbook(path, sheets):
    root = "http://schemas.openxmlformats.org/"
    ns = root + "spreadsheetml/2006/main"
    r = root + "officeDocument/2006/relationships"
    pkg = root + "package/2006/relationships"
    with ZipFile(path, "w", ZIP_DEFLATED) as z:
        parts, refs, types = [], [], []
        for i, rows in enumerate(sheets, 1):
            parts.append(f'<sheet name="Facts{i}" sheetId="{i}" r:id="r{i}"/>')
            refs.append(f'<Relationship Id="r{i}" Type="{r}/worksheet" Target="worksheets/t{i}.xml"/>')
            types.append(f'<Override PartName="/xl/worksheets/t{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
            body = []
            for j, row in enumerate(rows, 1):
                cells = "".join(
                    f'<c r="{chr(65+k)}{j}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
                    for k, v in enumerate(row)
                )
                body.append(f'<row r="{j}">{cells}</row>')
            z.writestr(f"xl/worksheets/t{i}.xml", f'<worksheet xmlns="{ns}"><sheetData>{"".join(body)}</sheetData></worksheet>')
        z.writestr("[Content_Types].xml", f'<Types xmlns="{root}package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   + "".join(types) + "</Types>")
        z.writestr("_rels/.rels", f'<Relationships xmlns="{pkg}"><Relationship Id="r1" Type="{r}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="{r}"><sheets>{"".join(parts)}</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{pkg}">{"".join(refs)}</Relationships>')


def inputs(root):
    a = root / "margin.xlsx"
    prices = [["Date", "Product", "Quantity", "ListPrice", "Discount", "MaterialCost"]]
    volumes = [["Date", "Product", "Quantity", "Users", "ConversionRate", "Frequency", "UnitsPerOrder"]]
    for year, units, price, cost in ((2014, 2, 25, 5), (2015, 4, 30, 6)):
        for month in range(1, 13):
            period = f"{year}-{month:02d}-01"
            prices.append([period, "Ink", units, price, ".2", cost])
            volumes.append([period, "Ink", units, 20, ".1", 1, 1])
    workbook(a, [prices, volumes])
    yield a, [0, 1], [
        "Review sales and profit", "Analyze prices and discounts", "Quantity drivers", "Costs", "Recommendations"
    ], "#4 components", ["profit_delta.bridge", "discount_pct.month", "residual.month",
                          "cost.month", "profit.item"], ["504.00", "20.00", "0.00", "10.00", "1224.00"]
    b = root / "activity.csv"
    b.write_text("OrderID,CustomerID,Date,Item,UnitPrice,Country,Quantity\n" + "".join(
        f"Q{i},Y,{2016+i//12}-{i%12+1:02d}-01,T,61,Island,1\n" for i in range(25)))
    yield b, [], [
        "2016-2018 GMV trend and forecast 2019-2021", "客户画像与复购", "市场", "商品排名", "订单件数分布"
    ], "第1项：对比回测", ["mae_gross.method", "per_buyer.frequency", "net.group", "gross.item",
                        "basket.band"], ["0.00", "1525.00", "1525.00", "1525.00", "61.00"]
    c = root / "buyers.csv"
    c.write_text("Date,Region,Item,Category,CustomerID,Age,Segment,Revenue,Rating,Units,Price\n"
                 "2019-01-01,Delta,Tool,X,Z,42,Plus,22,4,1,22\n"
                 "2019-01-02,Delta,Tool,X,Z,42,Plus,44,2,2,22\n"
                 "2019-01-03,Peak,Kit,Y,V,19,Base,33,5,1,33\n")
    yield c, [], [
        "Compare age and loyalty", "Product rating", "Regional sales", "Recommendations"
    ], "#2 by category", ["people.age_segment", "score.item", "sales.group", "sales.category"], [
        "1.00", "3.00", "66.00", "66.00"]
    d = root / "operations.xlsx"
    workbook(d, [
        [["Origin", "Market", "TransportMode", "Units", "InboundCost", "Duty", "DelayDays"],
         ["Port", "Hub", "Air", 6, 39, 3, 2], ["Port", "Hub", "Sea", 5, 25, 1, 7]],
        [["Market", "Season", "Units", "TotalStorageCost", "Utilization", "TurnoverRate"],
         ["Hub", "Busy", 3, 18, ".375", 4], ["Hub", "Quiet", 6, 21, ".625", 2]],
        [["Carrier", "Prime", "DeliveryCost", "ActualDeliveryDays", "OnTime", "Rating"],
         ["Fast", 1, 8, 1, 1, 5], ["Economy", 0, 5, 4, 0, 3]],
    ])
    yield d, [0, 1, 2], [
        "起运国和目的地按运输方式比较关税、延误和利润影响", "旺淡季仓储成本、利用率和周转率",
        "Prime与非Prime配送成本、时效、距离与满意度"
    ], "#3 承运商综合评估", ["unit_inbound.route", "util.season_market", "balanced.carrier"], [
        "6.50", "0.3750", "75.00"]


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with TemporaryDirectory() as folder:
        for i, (f, indexes, goals, follow, metrics, values) in enumerate(inputs(Path(folder))):
            question = "\n".join(f"{j}. {g}" for j, g in enumerate(goals, 1))
            with isolated(persistent=True) as profile, running(profile):
                rc, events = chrome(Account(), dict(
                    file=str(f), indexes=indexes, narrow=bool(i % 2),
                    questions=[question, follow], reopen=True, slides=True, audit=True))
            if rc:
                print("failed", i, [e.get("stage") for e in events], flush=True)
            assert rc == 0 and len(events) == 3 and events[-1]["stage"] == "done"
            first, second, done = events
            sections = first["objectives"]
            assert len(sections) == len(goals)
            for s, g, metric, value in zip(sections, goals, metrics, values, strict=True):
                assert g in s["title"]
                items = [first["panels"][j] for j in s["indices"]]
                assert any(p["key"] == metric and value in p["values"] for p in items), metric
            assert all(row["width"] and all(p["ok"] and p["unit"] for p in row["panels"])
                       for row in events[:2])
            if i == 0:
                assert sections[0]["checks"]
            if i == 1:
                projection = [p for p in first["panels"] if p["key"].endswith("_gross.future")]
                assert len(projection) == 4 and all(
                    len(p["values"]) == 36 and p["labels"][0].startswith("2019")
                    and p["labels"][-1].startswith("2021") for p in projection)
            if i == 3:
                assert sections[0]["gaps"] == ["realized_profit"] and sections[2]["gaps"] == ["distance"]
                assert sections[1]["checks"] and sections[2]["checks"]
            key = ("expense_1.month", "mae_gross.method", "score.category", "budget.carrier")[i]
            assert any(p["key"] == key for p in second["panels"])
            assert done["slides"] == len(goals)+1+sum(bool(s["gaps"])+bool(s["checks"]) for s in sections)
            print("B7", i+1, "4/4", len(first["panels"]), done["slides"], flush=True)


if __name__ == "__main__":
    run()
