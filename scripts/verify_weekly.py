"""Synthetic engineering check only. No model, database, customer file or UAT slot."""
from collections import Counter
import csv
from datetime import date, timedelta
from decimal import Decimal
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from time import perf_counter

from backend.local_tables.weekly import diagnose
from scripts.verify_table_brief import workbook


# Independent public fixtures, intentionally distinct from any facilitator materials.
FIELDS = ["RecordID", "Date", "Product", "Quantity", "SalesAmount", "RefundAmount",
          "NetVariableCost", "Currency", "Deadline"]
CHOICE = {"basis": "gross", "zone": "Asia/Shanghai", "asOf": "2026-03-09T10:00"}


def specimen(size, mode):
    rows = []
    for p in range(size):
        for i in range(14):
            sku = f"dev-{p:03d}"
            units, sales, refund, cost, deadline = 4, "40", "0", "20", "2026-03-20T00:00"
            if mode == "tied":
                units, cost = 20, "70.50"
            if p == size-1 and mode in ("action", "gap"):
                units, sales, cost = 200, "2000.05", "1950.05"
                if i == 10:
                    refund = "700.50"
                    if mode == "gap":
                        cost = ""
            if p == 0 and mode == "action":
                deadline = "2026-03-10T00:00"
                if i >= 7:
                    units, sales = 8, "60"
            rows.append([f"{p}/{i}", str(date(2026, 2, 23)+timedelta(days=i)), sku,
                         str(units), sales, refund, cost, "CNY", deadline])
    random.Random(791).shuffle(rows)
    return rows


def third_week():
    data = [FIELDS]
    for p in range(6):
        for i in range(7):
            day = date(2026, 3, 9) + timedelta(days=i)
            high = p == 5
            data.append([f"next-{p}-{i}", day.isoformat(), f"dev-{p:03d}",
                         "190" if high else "8" if p == 0 else "4",
                         "2000" if high else "70" if p == 0 else "40", "0",
                         "1960" if high else "20", "CNY", "2026-03-20T00:00"])
    return data


def verify(data, report, expected, status):
    """Audit each exported record against its original position, independently group in decimal units."""
    assert report["headers"] == FIELDS and report["currency"] == "CNY"
    assert report["status"] == status
    assert report["rows"] == len(report["records"]) == len(data)
    assert report["start"] == "2026-02-23" and report["end"] == "2026-03-08"
    assert report["totalFindings"] == len(expected)
    assert [(f["product"], f["kind"], Decimal(f["impact"])) for f in report["findings"]] == expected[:3]
    assert Counter(r["row"] for r in report["records"]) == Counter(range(2, len(data)+2))
    facts = {}
    for line in report["records"]:
        original = data[line["row"]-2]
        assert original == line["values"]
        _, day, sku, units, sales, refund, cost, _, _ = original
        week = int(day >= "2026-03-02")
        assert (sku, week) == (line["product"], line["week"])
        amount = Decimal(sales) - Decimal(cost) - Decimal(refund) if cost else None
        assert (Decimal(line["contribution"]) if line["contribution"] is not None else None) == amount
        facts.setdefault((sku, week), []).append((int(units), amount))
    assert report["products"] == len(report["items"]) == len(facts)//2
    assert {item["product"] for item in report["items"]} == {k[0] for k in facts}
    for item in report["items"]:
        for index, period in enumerate(item["weeks"]):
            group = facts[item["product"], index]
            assert period["days"] == len(group) == 7
            assert period["units"] == sum(q for q, _ in group)
            if any(v is None for _, v in group):
                assert period["contribution"] is None
            else:
                assert Decimal(period["contribution"]) == sum(v for _, v in group)


def trials():
    with TemporaryDirectory() as directory:
        for mode, size in [("clear", 6), ("gap", 6), ("action", 6), ("tied", 41), ("action", 100)]:
            data = specimen(size, mode)
            expected = []
            if mode == "action":
                expected = [("dev-000", "opportunity", Decimal("140")),
                            (f"dev-{size-1:03d}", "risk", Decimal("350.50"))]
            elif mode == "tied":
                expected = [(f"dev-{i:03d}", "risk", Decimal("213.50")) for i in range(size)]
            status = "findings" if expected else "insufficient" if mode == "gap" else "clear"
            for fmt in ("csv", "xlsx"):
                path = Path(directory, "practice."+fmt)
                if fmt == "csv":
                    with path.open("w", encoding="utf-8-sig", newline="") as stream:
                        csv.writer(stream).writerows([FIELDS, *data])
                else:
                    workbook(path, [[FIELDS, *data]])
                t0 = perf_counter()
                report = diagnose(path, "evidence", **CHOICE)
                elapsed = round((perf_counter()-t0)*1000, 1)
                verify(data, report, expected, status)
                if mode == "gap":
                    first = report["items"][-1]
                    assert first["rank"] == 1 and first["weeks"][1]["contribution"] is None
                    assert report["gaps"][0]["missingRows"] == [next(
                        i for i, row in enumerate(data, 2) if row[6] == "")]
                print(json.dumps(dict(mode=mode, products=size, rows=len(data), fmt=fmt, status=status,
                                      ms=elapsed, found=len(expected), shown=len(report["findings"]))))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    trials()
