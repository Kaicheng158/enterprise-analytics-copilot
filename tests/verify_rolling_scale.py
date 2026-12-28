"""Offline synthetic baseline / third-week acceptance. Run python -m tests.verify_rolling_scale."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZIP_DEFLATED, ZipFile

from backend.local_tables import operating_import as op
from backend.local_tables.preview import isolated_result
from scripts.verify_table_brief import workbook


def generated(count, skus):
    for n in range(count):
        day = n // skus % 21
        sku = n % skus
        qty = 3 if sku else (10 if 7 <= day < 14 else 1)
        yield n, day+5, sku, qty


def write_book(path, count, skus):
    # Eight-column import like tests.verify_operating_scale. Invoice numbers
    # repeat legitimately, so there is no unique RecordID in this variant.
    header = ["InvoiceNo", "StockCode", "Description", "Quantity", "InvoiceDate",
              "UnitPrice", "CustomerID", "Country"]
    workbook(path, [[header]])
    with ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    key = "xl/worksheets/t1.xml"
    before, end, after = parts.pop(key).partition(b"</sheetData>")
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)
        with archive.open(key, "w") as sheet:
            sheet.write(before)
            for i, day, sku, qty in generated(count, skus):
                row = i+2
                if i in (7*skus, 14*skus):
                    qty = -1
                price = "1.9500000000000002" if row % 51 == 0 else "1.95"
                sheet.write((f'<row r="{row}"><c r="A{row}"><v>{row//3}</v></c>'
                             f'<c r="B{row}" t="inlineStr"><is><t>S{sku}</t></is></c>'
                             f'<c r="C{row}" t="inlineStr"><is><t>Hidden</t></is></c>'
                             f'<c r="D{row}"><v>{qty}</v></c><c r="E{row}"><v>{46022+day}.75</v></c>'
                             f'<c r="F{row}"><v>{price}</v></c><c r="G{row}"><v>{row%500}</v></c>'
                             f'<c r="H{row}" t="inlineStr"><is><t>AU</t></is></c></row>').encode())
            sheet.write(end + after)


def run(count, skus, excel=False):
    # Day-major cycles. S0 is below the displayed ranks both before and
    # after the second week, but is the second week's clear sales leader.
    assert 21 * skus <= count <= (1_048_575 if excel else 3_000_000) and skus > 100
    with TemporaryDirectory(prefix="eac-rolling-scale-") as folder:
        path = Path(folder) / ("generated.xlsx" if excel else "generated.csv")
        if excel:
            write_book(path,count,skus)
            mapping = dict(day=4,sku=1,qty=3,price=5)
        else:
            with path.open("w", encoding="utf-8") as out:
                out.write("InvoiceDate,StockCode,Quantity,UnitPrice,RecordID\n")
                for n, day, sku, qty in generated(count, skus):
                    out.write(f"2026-01-{day:02d},S{sku},{qty},1.25,R{n}\n")
            mapping = dict(day=0,sku=1,qty=2,price=3,id=4)
        with path.open("rb") as src:
            digest = hashlib.file_digest(src,"sha256").hexdigest()
        key = "ab"*32
        choices = dict(confirmed=True, currency="AUD", basis="net", age=60, cycle=30,
                       chosen=dict(products=dict(sheet=0, mapping=mapping)))

        def worker(period, through, watch, prior):
            start = monotonic()
            args = dict(choices=dict(choices,period=period,through=through), digest=digest,
                        rolling=dict(key=key,watch=watch,prior=prior))
            payload = isolated_result("backend.local_tables.operating_import",path,args,op.ROLLING_OUTPUT,960)
            elapsed = round(monotonic()-start,3)
            doc = json.loads(payload)
            assert "rolling" in doc, (doc.get("error"),doc.get("gaps"))
            assert doc["gaps"] == [["products","","transaction_cost"]]
            stats = doc["report"]["summary"]["products"]
            expected = sum((i//skus % 21 < 14) == (period == "recent")
                           for i in range(49,count,51)) if excel else 0
            assert stats["rows"] == count and stats["normalizedPrices"] == expected
            assert b"Hidden" not in payload
            assert stats["groups"] == len(stats["weeks"])*skus
            state = doc["rolling"]
            assert state["complete"] and state["hasId"] == (not excel)
            return stats["weeks"], state, elapsed, len(payload)

        first, baseline, a, size = worker("recent","2026-01-18",[],"")
        third, review, b, returned = worker("single","2026-01-25",baseline["watch"],baseline["ids"])
        assert review["ids"] == "" and baseline["watch"][0] == "S0"
        assert len(set(baseline["coverage"] + review["coverage"])) == 1
        # Closed-form independent totals, including partial final cycles.
        cycles, rest = divmod(count,21*skus)
        expected, tracked = [], []
        for week in range(3):
            rows = 7*skus*cycles + max(0,min(7*skus,rest-week*7*skus))
            n = (rows + skus - 1)//skus
            qty = (n - int(excel and week > 0)) * (10 if week == 1 else 1)
            expected.append((rows, (rows-n)*3 + qty))
            tracked.append(qty)
        recorded = first + third
        assert [(w["rows"],w["qty"]) for w in recorded] == expected
        refunds = [0,195,195] if excel else [0,0,0]
        assert [w["refunds"] for w in recorded] == refunds
        assert [w["net"] for w in recorded] == [
            qty*(195 if excel else 125)-refunds[i] for i,(_,qty) in enumerate(expected)]
        assert all(w["contribution"] is None and w["days"] == 7 for w in recorded)
        assert [w["qty"] for w in baseline["watched"] + review["watched"] if w["sku"] == "S0"] == tracked
        assert len(baseline["ids"]) == (0 if excel else ((expected[0][0]+expected[1][0])*16+2)//3*4)
        print(json.dumps(dict(rows=count,skus=skus,bytes=path.stat().st_size,format=path.suffix,
                              baselineSeconds=a,reviewSeconds=b,baselineWorkerBytes=size,
                              reviewWorkerBytes=returned,weeklyNetCents=[w["net"] for w in recorded],
                              weeklyUnits=[w["qty"] for w in recorded],trackedUnits=tracked),sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--skus", type=int, default=4096)
    parser.add_argument("--xlsx",action="store_true")
    args = parser.parse_args()
    run(args.rows, args.skus, args.xlsx)
