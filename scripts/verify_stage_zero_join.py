"""Small offline skew and join probe. Not an enterprise or HTTP load test."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from backend.local_tables import engine, ranking
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook
from tests.test_pricing_contract import DRIVER, PRICE


def main():
    if not __debug__:
        raise SystemExit("Assertions required")
    with TemporaryDirectory() as tmp:
        rows = [[(date(2025, 12, 29) + timedelta(days=i)).isoformat(),
                 f"dev{s:03}", 10000 if s == 99 else 5, 20, 0, 12]
                for s in range(100) for i in range(14)]
        driver = [r[:3] + [r[2], 1, 1, 1] for r in reversed(rows)]
        path = Path(tmp) / "dev.xlsx"

        def save():
            workbook(path, [[PRICE + ["MaterialCost"], *rows], [DRIVER, *driver]])

        def run(_):
            start = perf_counter()
            report = engine.analyze(path, [0, 1], lambda *_: None)
            assert report["links"] == 1400 and report["rows"] == 2800
            panel = next(p for p in ranking.candidate_panels(report)
                         if p["metric"] == "profit" and p["by"] == "item")
            assert len(panel["rows"]) == 100
            assert sum(Decimal(r[1]) for r in panel["rows"]) == 14 * (10000 + 5 * 99) * 8
            return round(perf_counter() - start, 3)

        save()
        print("Isolated internal join, seconds", run(1))
        with ThreadPoolExecutor(4) as pool:
            print("Concurrent internal joins, seconds", list(pool.map(run, range(4))))
        driver[0][0] = "2026-01-24"
        save()
        try:
            run(1)
        except Stop as error:
            assert str(error) == "mismatch"
            print("Cross-day mismatch rejected")
        else:
            raise AssertionError("Unmatched product-day join was accepted")


if __name__ == "__main__":
    main()
