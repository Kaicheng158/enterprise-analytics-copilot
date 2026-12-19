"""Post-implementation generated cases, never an independent business holdout."""

from decimal import Decimal
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import sleep
from uuid import uuid4
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.verify_tables import LocalSession, isolated, running, chrome
from scripts.verify_history import project


def book(source):
    rng = Random(415786)
    permutation = rng.sample(range(5), 5)
    sums = [0] * 6
    headers = ["地区", "销售额（CNY）", "月份", "备注", "渠道"]

    def line(n, row):
        cells = "".join(
            f'<c r="{chr(66+j)}{n}" t="inlineStr"><is><t>{escape(row[i])}</t></is></c>'
            for j, i in enumerate(permutation)
        )
        return f'<row r="{n}">{cells}</row>'

    root = "http://schemas.openxmlformats.org/"
    ns = root + "spreadsheetml/2006/main"
    rel = root + "officeDocument/2006/relationships"
    with ZipFile(source, "w", compression=ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            '<Types xmlns="' + root + 'package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            + "".join(
                f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                for i in [1, 2]
            )
            + "</Types>",
        )
        z.writestr(
            "_rels/.rels",
            f'<Relationships xmlns="{root}package/2006/relationships"><Relationship Id="r1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        )
        z.writestr(
            "xl/workbook.xml",
            f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets><sheet name="Summary" sheetId="1" r:id="r1"/><sheet name="Events" sheetId="2" r:id="r2"/></sheets></workbook>',
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<Relationships xmlns="{root}package/2006/relationships">'
            + "".join(
                f'<Relationship Id="r{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                for i in [1, 2]
            )
            + "</Relationships>",
        )
        start = f'<worksheet xmlns="{ns}"><sheetData>'
        end = "</sheetData></worksheet>"
        z.writestr(
            "xl/worksheets/sheet1.xml",
            start + line(1, headers) + line(2, ["Test", "9000000", "2021-01-01", "", ""]) + end,
        )
        with z.open("xl/worksheets/sheet2.xml", "w") as stream:
            stream.write((start + line(4, headers)).encode())
            for i in range(5729):
                month = rng.randrange(6)
                value = rng.randrange(100, 950) * (1 if month % 2 else -1)
                sums[month] += value
                stream.write(
                    line(
                        i + 5,
                        [f"G{i%4}", str(Decimal(value) / 100), f"2021-{month+1:02}-01", "<note>", "A"],
                    ).encode()
                )
            stream.write(end.encode())
    return sums


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    with isolated() as profile, running(profile), TemporaryDirectory() as tmp:
        client = LocalSession()
        source = Path(tmp) / "generated.xlsx"
        expected = book(source)
        rc, checks = chrome(
            client,
            dict(file=str(source), indexes=[1], narrow=True, questions=["销售趋势", "地区", "展开"]),
        )
        assert rc == 0 and len(checks) == 4 and checks[-1]["stage"] == "done", [
            x.get("stage") for x in checks
        ]
        for r in checks[:-1]:
            assert r["rows"] == 5729 and r["width"] and all(p["ok"] for p in r["panels"])
        values = checks[0]["panels"][0]["values"]
        assert [Decimal(x) * 100 for x in values] == expected
        assert checks[1]["panels"] == checks[2]["panels"]
        print("Generated mixed-sign XLSX 3/3", flush=True)
        pid = project(client, "Limits")
        base = "/product-api/v2/projects/" + pid + "/tables/"
        for raw, reason in [
            (b"Date,Revenue (%)\n2021-01-01,1\n", "schema"),
            (b"x" * 4097 + b"\n", "format"),
            (b"date,sales," + b"field," * 63 + b"\n", "limit"),
        ]:
            path = base + str(uuid4())
            headers = {"Content-Type": "application/octet-stream"}
            client.call(path + "/upload/csv", raw, headers=headers)
            for _ in range(70):
                view = client.call(path)
                if view["stage"] == "failed":
                    break
                sleep(0.2)
            assert view["stage"] == "failed" and view["reason"] == reason
            client.call(path + "/ask", {"text": "sales"}, expected=(409,))
        print("Bad inputs refused without report 3/3", flush=True)


if __name__ == "__main__":
    main()
