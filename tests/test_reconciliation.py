"""Independent row arithmetic, cutoffs and preflight rejection."""
from datetime import date
from types import SimpleNamespace
import unittest
from fastapi import HTTPException
from backend.product_facade.reconciliation import align, inspect_side, reconcile


def table(*items):
    fields = [SimpleNamespace(role=k) for k in ("date", "order_id", "paid")]
    rows = [[SimpleNamespace(value=x, location=SimpleNamespace(row=n)) for x in raw]
            for n, raw in enumerate(items, 2)]
    return SimpleNamespace(rows=rows, columns=fields)


class SettlementTests(unittest.TestCase):
    def test_grain(self):
        good = ("2024-02-29", "00a", "0.01")
        for bad in [good, ("2024-02-01", "00a", "1"), ("2024-02-02", "001 ", "1"),
                    ("2024-02-01", "", "1"), ("2024-02-01", "X", None),
                    ("2024-02-01", "X", "0.001"), ("2024-02-01", "X", "-3"),
                    ("2024-03-01", "X", "1"), ("2024-01-31", "Y", "2")]:
            with self.assertRaises(HTTPException):
                inspect_side(table(good, bad), "paid", date(2024, 3, 1))

    def test_limit_and_case(self):
        entries = [("2024-02-02", str(n), "2") for n in range(198)]
        entries.extend([("2024-02-01", v, "0") for v in ("A","a")])
        rows, month = inspect_side(table(*entries), "paid", date(2024, 3, 1))
        self.assertEqual((len(rows), month), (200, "2024-02"))
        with self.assertRaises(HTTPException):
            inspect_side(table(*entries, ("2024-02-03", "B", "1")), "paid", date(2024, 3, 1))

    def test_distinct_assets(self):
        a = SimpleNamespace(revision=SimpleNamespace(asset_id=1))
        with self.assertRaises(HTTPException):
            align(a, a)

    def test_manual_example_and_no_net_shortcut(self):
        def side(**amounts):
            return {k: ("2024-03-01", v, i) for i, (k, v) in enumerate(amounts.items(), 2)}
        result = reconcile(side(A=1000, B=200), side(A=999, C=100))
        self.assertEqual(result["delta"], "-101")
        self.assertEqual(result["parts"], dict(equal="0", orders="-200", settlements="100", changed="-1"))
        result = reconcile(side(A=10, B=0), side(A=0, C=10))
        self.assertEqual(result["delta"], "0")
        self.assertEqual(result["counts"]["equal"], 0)
        self.assertEqual(len(result["rows"]), 3)
