"""Synthetic XLSX regression, including a confirmed exclusion and duplicate removal.

Run python -B -m scripts.verify_large_import for a small smoke test, or add
--rows 500000 for a large workbook. Use --styled-blanks for eight extra cells
per data row. No external source, service or model needed.
"""

import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile, ZIP_DEFLATED

from backend.local_tables import routes, worker


def workbook(path, rows, *, styled_blanks=False):
    """Stream sales lines with shared strings, one blank amount and one duplicate."""
    headers = ["Date", "Region", "Item", "Quantity", "UnitPrice", "Revenue", "Category", "CustomerID", "LineRef"]
    strings = headers + [f"Region-{n}" for n in range(8)] + [f"Item-{n}" for n in range(40)]
    strings.extend(f"Group-{n}" for n in range(5))
    root = "http://schemas.openxmlformats.org/"
    ns = root + "spreadsheetml/2006/main"
    rel = root + "officeDocument/2006/relationships"
    pkg = root + "package/2006/relationships"
    fmt = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    total = 0
    with ZipFile(path, "x", ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'<Types xmlns="{root}package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   f'<Override PartName="/xl/workbook.xml" ContentType="{fmt}.sheet.main+xml"/>'
                   f'<Override PartName="/xl/worksheets/sales.xml" ContentType="{fmt}.worksheet+xml"/>'
                   f'<Override PartName="/xl/sharedStrings.xml" ContentType="{fmt}.sharedStrings+xml"/></Types>')
        z.writestr("_rels/.rels", f'<Relationships xmlns="{pkg}"><Relationship Id="r1" '
                   f'Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'
                   '<sheet name="Sales" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{pkg}">'
                   f'<Relationship Id="r1" Type="{rel}/worksheet" Target="worksheets/sales.xml"/>'
                   f'<Relationship Id="r2" Type="{rel}/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{ns}">' +
                   "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
        with z.open("xl/worksheets/sales.xml", "w") as stream:
            stream.write(f'<worksheet xmlns="{ns}"><sheetData><row r="1">'.encode())
            for i in range(len(headers)):
                stream.write(f'<c r="{chr(i+65)}1" t="s"><v>{i}</v></c>'.encode())
            stream.write(b"</row>")
            for n in range(1, rows + 1):
                # Last line reuses line 1. Every other line has a distinct synthetic reference.
                i = n if n < rows else 1
                r = n + 1
                day = 45658 + i % 365
                region = i % 8
                item = i * 13 % 40
                units = 1 + i * 7 % 11
                cents = 100 + i * 673 % 9901
                amount = units * cents
                if n < rows - 1:
                    total += amount
                sales = "" if n == rows - 1 else f'<c r="F{r}"><v>{amount//100}.{amount%100:02d}</v></c>'
                trailing = "".join(f'<c r="{c}{r}" s="0"/>' for c in "JKLMNOPQ") if styled_blanks else ""
                stream.write((f'<row r="{r}"><c r="A{r}"><v>{day}</v></c>'
                              f'<c r="B{r}" t="s"><v>{9+region}</v></c>'
                              f'<c r="C{r}" t="s"><v>{17+item}</v></c>'
                              f'<c r="D{r}"><v>{units}</v></c>'
                              f'<c r="E{r}"><v>{cents//100}.{cents%100:02d}</v></c>{sales}'
                              f'<c r="G{r}" t="s"><v>{57+item%5}</v></c>'
                              f'<c r="H{r}"><v>{100000+i*1381%65521}</v></c>'
                              f'<c r="I{r}"><v>{i}</v></c>{trailing}</row>').encode())
            stream.write(b"</sheetData></worksheet>")
    return total


def verify(folder, rows, total):
    """Process the generated input through both real, supervised worker launches."""
    if not __debug__:
        raise RuntimeError("Assertions required")
    path = folder / "input.xlsx"
    if not path.is_file() or path.is_symlink() or set(folder.iterdir()) != {path}:
        raise ValueError("Require a fresh temporary directory containing only the synthetic workbook")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    worker.write(folder / "meta", dict(format="xlsx", digest=digest, prepare=True))
    print(f"synthetic XLSX · {rows} rows · 9 data columns · {path.stat().st_size} bytes", flush=True)

    def process(expected):
        worker.write(folder / "progress", dict(stage="queued", rows=0))
        started = monotonic()
        routes.process(folder)
        result = json.loads((folder / "progress").read_text())
        print(f"expected {expected}, got {result['stage']} in {monotonic() - started:.2f}s", flush=True)
        assert result["stage"] == expected, result.get("reason")
        return result

    review = process("review")
    quality = review["quality"]
    assert quality["total"] == rows and quality["duplicates"] == quality["incomplete"] == 1
    assert not (folder / "report").exists()
    worker.write(folder / "decision", dict(ticket=review["ticket"], duplicates="remove", incomplete="exclude"))
    ready = process("ready")
    assert ready["quality"] == quality and ready["excluded"] == ["duplicates", "incomplete"]
    raw = (folder / "report").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == ready["checksum"]
    report = json.loads(raw)
    assert report["digest"] == digest and report["basis"] == worker.BASIS
    assert report["rows"] == ready["rows"] == rows - 2
    assert len(report["sources"]) == 1
    source = report["sources"][0]
    assert source["rows"] == rows - 2 and source["start"] == 2 and source["end"] == rows - 1
    assert sum(n for _, _, _, n in report["cells"]) == rows - 2
    sales = sum(Decimal(metrics["sales"]) for _, _, metrics, _ in report["cells"])
    assert sales == Decimal(total) / 100
    print(f"PASS {rows - 2} retained · sales {sales:.2f}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--styled-blanks", action="store_true")
    parser.add_argument("--rows", default=5000, type=int)
    args = parser.parse_args()
    if not __debug__ or not 8 <= args.rows <= 750000:
        parser.error("Require Python assertions and 8 to 750000 input records")
    with TemporaryDirectory(prefix="eac-large-import-") as directory:
        folder = Path(directory)
        print("Styled trailing cells per row:", 8 if args.styled_blanks else 0, flush=True)
        amount = workbook(folder / "input.xlsx", args.rows, styled_blanks=args.styled_blanks)
        verify(folder, args.rows, amount)


if __name__ == "__main__":
    main()
