"""Opt-in synthetic cleaned export probe. Run python -B -m tests.verify_million_export.

Freeze: XLSX_ROWS+1 distinct sales lines and two columns, single CSV source.
Require a supervised clean export, two valid worksheets with repeated headers,
exact source order through the split, and a complete independent value check.
"""
from hashlib import file_digest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZipFile

from backend.local_tables import preview, reader


def verify():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    count = reader.XLSX_ROWS + 1
    with TemporaryDirectory(prefix="eac-synthetic-split-") as root:
        path = Path(root) / "input.csv"
        with path.open("w", encoding="utf-8") as stream:
            stream.write("Product,Sales\n")
            for n in range(count):
                stream.write(f"P{n%257},{n}\n")
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
        source = dict(index=0, encoding="utf-8-sig", header=1, rows=count, start=2, end=count+1)
        print(count, "unique synthetic CSV rows, bytes", path.stat().st_size, flush=True)
        started = monotonic()
        payload = preview.isolated_page(path, digest=digest, until=0, selected=[0], sheet=0,
                                        preparation=dict(sources=[source], excluded=[]), export="xlsx")
        print("supervised XLSX export seconds", round(monotonic()-started, 2), "bytes", len(payload), flush=True)
        n = 0
        with ZipFile(BytesIO(payload)) as z:
            sheets = [name for name in z.namelist() if name.startswith("xl/worksheets/")]
            assert len(sheets) == 2
            for sheet, expected in zip(sheets, [1_048_575, 2]):
                records = reader.records(z, sheet, {}, preserve=True)
                assert next(records) == (1, ["Product", "Sales"], set())
                for i, (r, values, formulas) in enumerate(records, 1):
                    assert i + 1 == r <= reader.XLSX_ROWS and not formulas
                    assert values == [f"P{n%257}", str(n)]
                    n += 1
                assert i == expected
        assert n == count
        print("checked rows", n, "PASS", flush=True)


if __name__ == "__main__":
    verify()
