from copy import deepcopy
import unittest

from fastapi import HTTPException

from backend.local_tables import operating as op, enterprise_demo as demo
from backend.local_tables.enterprise_policy import Denied


class OperatingTests(unittest.TestCase):
    def setUp(self):
        self.data = deepcopy(op.EXAMPLE)

    def run_check(self, **overrides):
        return op.run(self.data, dict(op.DEFAULT, **overrides))

    def test_restatement_balances_week_by_week(self):
        settled, order = self.run_check(), self.run_check(refund="order")
        self.assertEqual([r["contribution"] for r in settled["products"]], [8000, 5000, -10000])
        self.assertEqual([r["contribution"] for r in order["products"]], [-2000, 5000])
        self.assertEqual(order["findings"][0], ["loss", "Cloud Tote", 2000, op.START])
        self.assertEqual(op.differences(settled, order), [
            ["products", op.START+" · Cloud Tote", "contribution", 8000, -2000],
            ["products", "2026-03-16 · Cloud Tote", "contribution", -10000, None]])
        self.assertEqual(len(settled["findings"]), 3)
        self.assertEqual(self.run_check(cost="unit")["products"][0]["contribution"], -1180000)

    def test_split_refund_future_refund_and_duplicate(self):
        row = self.data["refunds"][0]
        self.data["refunds"] += [dict(row, id="R2", amount=2500),
                                 dict(row, id="R3", amount=10000, day="2026-03-23")]
        self.assertEqual(self.run_check(refund="order")["products"][0]["contribution"], -4500)
        self.data["refunds"].append(row)
        self.assertEqual(self.run_check()["missing"], ["products"])

    def test_no_estimation_or_false_all_clear(self):
        self.data["orders"][0]["cost"] = False
        self.data["lots"][0]["received"] = None
        self.data["purchases"][0]["customer"] = ""
        self.data["invoices"][0]["due"] = None
        result = self.run_check()
        self.assertEqual(result["state"], "incomplete")
        self.assertEqual(result["missing"], ["products", "customers", "stock", "invoices"])
        self.assertIsNone(result["stock"][0]["tied"])

    def test_cycle_and_incomplete_coverage(self):
        self.assertEqual([r["state"] for r in self.run_check(cycle=40)["customers"]], ["late", "current"])
        self.assertEqual(self.run_check(cycle=41)["customers"][0]["state"], "current")
        self.data["from"] = "2026-02-01"
        self.assertEqual(self.run_check(cycle=90)["customers"][0]["state"], "unknown")

    def test_stock_and_receivables(self):
        result = self.run_check()
        self.assertEqual([r["state"] for r in result["stock"]], ["stale", "new", "empty"])
        self.assertEqual(result["stock"][0]["tied"], 32000)
        self.assertEqual([r["state"] for r in result["invoices"]], ["overdue", "pending", "dispute"])
        self.assertEqual(result["invoices"][0]["balance"], 25000)
        self.data["allocations"].append(dict(self.data["allocations"][0], day="2026-03-23", id="A3"))
        self.assertEqual(self.run_check()["invoices"], result["invoices"])
        self.data["invoices"][0]["due"] = op.END
        self.assertEqual(self.run_check(age=91, cycle=41)["state"], "clear")
        self.data["lots"][0]["asof"] = "2026-03-21"
        self.assertEqual(self.run_check()["missing"], ["stock"])

    def test_unverified_basis_not_published_and_no_invalid_purchase_anchor(self):
        args = [b"x"*32, 4, "b", "", None]
        params = dict(version="", rules=dict(op.DEFAULT, cost="unit"))
        _, result = demo.simulate(*args, "compare", params)
        with self.assertRaises(HTTPException) as exc:
            demo.simulate(*args, "publish", dict(params, receipt=result["receipt"]))
        self.assertEqual(exc.exception.status_code, 422)
        self.data["purchases"][0]["valid"] = False
        customers = {r["customer"]: r["state"] for r in self.run_check()["customers"]}
        self.assertEqual(customers, {"C-014": "unknown", "C-038": "current"})
        self.assertEqual(op.run(op.EXAMPLE, dict(op.DEFAULT, refund="order"))["total"], 4)

    def test_strict_schema(self):
        for obj in (dict(age=True), dict(refund="sql"), dict(cycle=121), dict(cost="unknown"),
                    dict(extra=0), dict(cycle=0), dict(age=13), dict(age=20.5)):
            with self.assertRaises(ValueError):
                self.run_check(**obj)

    def test_preview_binds_choices_scope_and_history(self):
        args = [b"x"*32, 3, "a", "", None]
        params = dict(version="", rules=op.DEFAULT)
        _, result = demo.simulate(*args, "compare", params)
        publish = dict(params, receipt=result["receipt"])
        for args2, bad in ((args, dict(publish, rules=dict(op.DEFAULT, cycle=40))),
                           (args, dict(publish, role="owner")), (args[:2]+["b", "", None], publish)):
            with self.assertRaises(HTTPException):
                demo.simulate(*args2, "publish", bad)
        with self.assertRaises(HTTPException):
            demo.simulate(*args, "publish", publish, epoch="after-deletion")
        with self.assertRaises(HTTPException):
            demo.simulate(args[0], args[1]+600, *args[2:], "publish", publish)
        doc, v1 = demo.simulate(*args, "publish", publish)
        old = deepcopy(v1["history"])
        args[3:] = ["v1", doc]
        params = dict(version="v1", rules=dict(op.DEFAULT, refund="order"))
        _, view = demo.simulate(*args, "compare", params)
        doc, v2 = demo.simulate(*args, "publish", dict(params, receipt=view["receipt"]))
        self.assertEqual(v2["active"], 2)
        self.assertEqual(v2["history"][0]["report"], old[0]["report"])
        self.assertEqual(v2["history"][0]["state"], "archived")
        _, revoked = demo.simulate(*args, "revoke", {"version":"v1"})
        self.assertEqual(revoked["active"], 0)
        self.assertEqual(revoked["history"][-1]["state"], "revoked")
        doc["events"].pop()
        with self.assertRaises(Denied):
            demo.simulate(*args, "read", {})
