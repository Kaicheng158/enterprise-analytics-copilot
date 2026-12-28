"""Isolated worker check on generated data only. Run as python -m tests.verify_operating_scale."""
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
    for row in range(count):
        sku = row % skus
        day = 5 + row // skus % 14
        quantity = 3 if sku else (10 if row else -1)
        yield day, sku, quantity


def write_book(path, count, skus):
    # Reuse the fixture's workbook envelope. Stream sheet XML to avoid materializing
    # the full dataset either for generation or for verification.
    header = ["InvoiceNo","StockCode","Description","Quantity","InvoiceDate","UnitPrice","CustomerID","Country"]
    workbook(path, [[header]])
    with ZipFile(path) as archive:
        parts = {name:archive.read(name) for name in archive.namelist()}
    key = "xl/worksheets/t1.xml"
    before, end, after = parts.pop(key).partition(b"</sheetData>")
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, payload in parts.items():
            archive.writestr(name, payload)
        with archive.open(key, "w") as sheet:
            sheet.write(before)
            for n, (day, sku, qty) in enumerate(generated(count,skus),2):
                # Excel serial includes a time. Multiple lines can share an invoice.
                price = "1.9500000000000002" if n % 51 == 0 else "1.95"
                sheet.write((f'<row r="{n}"><c r="A{n}"><v>{n//3}</v></c>'
                             f'<c r="B{n}" t="inlineStr"><is><t>S{sku}</t></is></c>'
                             f'<c r="C{n}" t="inlineStr"><is><t>Hidden</t></is></c>'
                             f'<c r="D{n}"><v>{qty}</v></c><c r="E{n}"><v>{46022+day}.75</v></c>'
                             f'<c r="F{n}"><v>{price}</v></c><c r="G{n}"><v>{n%500}</v></c>'
                             f'<c r="H{n}" t="inlineStr"><is><t>AU</t></is></c></row>').encode())
            sheet.write(end + after)


def run(count, skus, excel):
    assert 14 * skus <= count <= (1_048_575 if excel else 3_000_000) and skus > 1
    with TemporaryDirectory(prefix="eac-sales-stress-") as folder:
        path = Path(folder) / ("generated.xlsx" if excel else "generated.csv")
        if excel:
            write_book(path, count, skus)
        else:
            with path.open("w", encoding="utf-8") as out:
                out.write("InvoiceDate,StockCode,Quantity,UnitPrice\n")
                for day, sku, quantity in generated(count, skus):
                    out.write(f"2026-01-{day:02d},S{sku},{quantity},1.25\n")
        with path.open("rb") as src:
            digest = hashlib.file_digest(src,"sha256").hexdigest()

        def worker(choices):
            payload = isolated_result("backend.local_tables.operating_import", path,
                                      dict(choices=choices,digest=digest), op.MAX_OUTPUT, 960)
            assert b"Hidden" not in payload
            return json.loads(payload), len(payload)

        start = monotonic()
        info, _ = worker(None)
        inspected = monotonic()
        assert "options" in info, info.get("error")
        option = info["options"][0]
        assert option["transactions"] and option["from"] == "2026-01-05" and option["through"] == "2026-01-18"
        chosen = dict(products=dict(sheet=0, mapping={k:v[0] for k,v in option["columns"].items()}))
        answer, size = worker(dict(confirmed=True,chosen=chosen,currency="AUD",basis="net",age=60,
                                  cycle=30,through="2026-01-18",period="recent"))
        done = monotonic()
        report = answer["report"]
        summary = report["summary"]["products"]
        leaders = (count + skus - 1) // skus
        expected = (leaders-1)*10 + (count-leaders)*3
        price = 195 if excel else 125
        assert summary["rows"] == summary["included"] == count
        assert summary["groups"] == 2 * skus
        assert summary["normalizedPrices"] == ((count+1)//51 if excel else 0)
        assert sum(w["qty"] for w in summary["weeks"]) == expected
        assert sum(w["net"] for w in summary["weeks"]) == (expected-1)*price
        assert report["findings"] == [["reversal","S0",price,"2026-01-05"]]
        assert any(r[0] == 2 for r in answer["evidence"]["products"]["rows"])
        print(json.dumps(dict(rows=count, skus=skus, bytes=path.stat().st_size, format=path.suffix,
                              inspect=round(inspected-start,3), check=round(done-inspected,3),
                              netCents=(expected-1)*price, qty=expected, groups=summary["groups"],
                              responseBytes=size, findings=report["findings"]),sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows",type=int,default=1_000_000)
    parser.add_argument("--skus",type=int,default=4096)
    parser.add_argument("--xlsx", action="store_true")
    args = parser.parse_args()
    run(args.rows, args.skus, args.xlsx)
