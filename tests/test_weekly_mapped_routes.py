"""Public synthetic inputs, real ASGI routes and bounded worker. No model or external requests."""

from datetime import date, timedelta
from hashlib import sha256
from unittest import TestCase
from uuid import uuid4

from scripts.verify_table_brief import workbook
from tests import test_weekly
from tests.test_weekly_revisions import set_format


def daily():
    # No RecordID or deadline. Both revenue columns look plausible but differ.
    rows = [["Daily figures"], [], ["商品名称", "销售金额", "GMV", "日期", "发货件数",
                                    "备注", "退款金额", "币种", "UnitCost"]]
    for i in range(14):
        day = date(2026, 1, 5) + timedelta(days=i)
        rows.append(["Item-A", "200", "300", day.isoformat(), "10", "unrelated-note", "0", "AUD", "12"])
    return rows


def mapping(sheet=0):
    return dict(sheet=sheet, header=3, cols=[None, 3, 0, 4, 1, 6, 8, 7, None],
                currency=None, costMode="unit")


class WeeklyMappedRoutes(TestCase):
    def setUp(self):
        self.fixture = test_weekly.WeeklyTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.post, self.access = self.fixture.api()
        self.fixture.data = daily()

    def ok(self, op, opts, body, fmt="csv"):
        reply = self.post(op, opts, body, fmt=fmt)
        self.assertEqual(reply.status_code, 200, reply.text[:100])
        self.assertIn("no-store", reply.headers["cache-control"])
        return reply.json()

    def select(self, body, selection, fmt="csv"):
        first = self.ok("inspect", {}, body, fmt)
        self.assertIn("mapping", first)
        self.assertNotIn("sample", first)
        self.assertNotIn("items", first)
        self.assertNotIn("Item-A", str(first))
        self.assertNotIn("unrelated-note", str(first))
        return dict(mapping=selection, ticket=first["ticket"], until=first["until"])

    def confirm(self, body, selection, fmt="csv"):
        selected = self.select(body, selection, fmt)
        scope = self.ok("inspect", selected, body, fmt)
        self.assertNotEqual(scope["ticket"], selected["ticket"])
        self.assertEqual(scope["until"], selected["until"])
        return dict(test_weekly.JANUARY, mapping=selection, ticket=scope["ticket"],
                    until=scope["until"], confirmed=True)

    def test_real_workbook_second_sheet_replay_source_and_units(self):
        path = self.fixture.root / "columns.xlsx"
        workbook(path, [[["instructions"], ["nothing to import"]], daily()])
        body = path.read_bytes()
        opts = self.confirm(body, mapping(1), "xlsx")
        summary = self.ok("check", opts, body, "xlsx")
        self.assertNotIn("records", summary)
        self.assertEqual(summary["sheet"], "Facts2")
        self.assertEqual(summary["items"][0]["weeks"][1]["contribution"], "560.00")
        self.assertIn("Quantity", summary["formula"])
        source = summary["sourceMapping"]
        self.assertEqual((source["sheet"], source["header"]), (1, 3))
        self.assertEqual([f["column"] for f in source["fields"]],
                         [None, "D", "A", "E", "B", "G", "I", "H", None])
        self.assertEqual(source["fields"][6]["title"], "UnitCost")
        proof = dict(opts, receipt=summary["receipt"])
        details = self.ok("evidence", proof, body, "xlsx")
        self.assertEqual({k: details[k] for k in summary}, summary)
        self.assertEqual(details["sourceSHA256"], sha256(body).hexdigest())
        self.assertNotIn("unrelated-note", str(details))
        self.assertEqual([r["row"] for r in details["records"]], list(range(4, 18)))
        for record in details["records"]:
            row = daily()[record["row"] - 1]
            self.assertEqual(record["values"][1:], [row[3], row[0], "10", "200", "0", "12", "AUD", ""])
            self.assertEqual(record["contribution"], "80.00")
        self.assertEqual(path.read_bytes(), body)

    def test_discovery_ticket_has_no_calculation_authority_and_cannot_cross_project(self):
        body = self.fixture.source().read_bytes()
        selected = self.select(body, mapping())
        invalid = dict(test_weekly.JANUARY, confirmed=True, **selected)
        self.assertEqual(self.post("check", invalid, body).status_code, 409)
        self.assertEqual(self.post("inspect", selected, body, csrf="no").status_code, 403)
        self.assertEqual(self.post("inspect", selected, body, pid=uuid4()).status_code, 409)
        self.assertEqual(self.post("inspect", selected, body+b"\n").status_code, 409)
        self.assertEqual(self.post("inspect", dict(selected, until=0), body).status_code, 410)
        for bad in (dict(header=True), dict(sheet=0.0), dict(cols=[1]*9), dict(costMode="guess"),
                    dict(cols=[None]*9), dict(currency="AUD"), dict(extra=True)):
            response = self.post("inspect", dict(selected, mapping=mapping() | bad), body)
            self.assertEqual(response.status_code, 422, bad)
            self.assertNotIn("Item-A", response.text)
        self.access.project_version += 1
        self.assertEqual(self.post("inspect", selected, body).status_code, 409)

    def test_column_reassignment_and_cost_basis_need_a_new_scope(self):
        self.fixture.data[2][8] = "Cost"
        body = self.fixture.source().read_bytes()
        opts = self.confirm(body, mapping())
        report = self.ok("check", opts, body)
        proof = dict(opts, receipt=report["receipt"])
        other = mapping()
        other["cols"][4] = 2
        line = dict(mapping(), costMode="line")
        for changed in (other, line):
            for op, args in (("check", opts), ("evidence", proof)):
                output = self.post(op, dict(args, mapping=changed), body)
                self.assertEqual(output.status_code, 409)
                self.assertNotIn("records", output.text)
        self.assertEqual(self.post("check", dict(opts, confirmed=False), body).status_code, 422)
        renewed = self.confirm(body, line)
        replay = self.ok("check", renewed, body)
        self.assertEqual(report["items"][0]["weeks"][1]["contribution"], "560.00")
        self.assertEqual(replay["items"][0]["weeks"][1]["contribution"], "1316.00")
        self.assertNotEqual(report["receipt"], replay["receipt"])
        self.assertEqual(self.post("evidence", dict(renewed, receipt=report["receipt"]), body).status_code, 409)

    def test_omitted_refund_cost_and_currency_are_never_invented(self):
        # Keep only four required roles. The user explicitly provides a currency.
        self.fixture.data = [row[:5] for row in daily()]
        body = self.fixture.source().read_bytes()
        selected = dict(mapping(), cols=[None, 3, 0, 4, 1, None, None, None, None], costMode="line", currency="AUD")
        opts = self.confirm(body, selected)
        report = self.ok("check", opts, body)
        self.assertEqual(report["status"], "insufficient")
        self.assertEqual(report["findings"], [])
        weekly = report["items"][0]["weeks"][1]
        self.assertEqual((weekly["units"], weekly["sales"]), (70, "1400.00"))
        for key in ("cost", "refund", "contribution"):
            self.assertIsNone(weekly[key])
        self.assertEqual(report["currency"], "AUD")
        self.assertEqual(self.post("check", dict(opts, mapping=dict(selected, currency="USD")), body).status_code, 409)

    def test_excel_date_error_uses_original_row_and_column(self):
        path = set_format(self.fixture.source("xlsx"), "I9", 14, "46027")
        body = path.read_bytes()
        selected = self.select(body, mapping(), "xlsx")
        response = self.post("inspect", selected, body, fmt="xlsx")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json(), {"detail": "weekly_mapped_date:G:I9"})

    def test_signed_followup_uses_separate_physical_mapping_and_keeps_original_proof(self):
        original = self.fixture.source().read_bytes()
        opts = self.confirm(original, mapping())
        baseline = self.ok("check", opts, original)
        proof = dict(opts, receipt=baseline["receipt"])
        following = [["Item", "Cost", "SalesAmount", "Day", "Qty", "RefundAmount"]]
        for i in range(7):
            following.append(["Item-A", "11", "100", (date(2026, 1, 19)+timedelta(days=i)).isoformat(), "2", "0"])
        next_map = dict(sheet=0, header=1, cols=[None, 3, 0, 4, 2, 5, 1, None, None], currency="AUD", costMode="line")
        self.fixture.data = following
        body = original + self.fixture.source("xlsx").read_bytes()
        choices = dict(proof, split=len(original), nextFormat="xlsx", nextMapping=next_map,
                       nextConfirmed=True, nextAsOf="2026-01-26T00:00")
        good = self.ok("followup", choices, body)
        self.assertEqual(good["receipt"], baseline["receipt"])
        self.assertEqual(good["items"][0]["current"]["contribution"], "623.00")
        self.assertEqual(good["nextMapping"], next_map)
        self.assertNotIn("records", good)
        self.assertEqual(self.post("followup", dict(choices, nextConfirmed=False), body).status_code, 422)
        following[4][1] = ""
        missing = self.ok("followup", choices, original+self.fixture.source("xlsx").read_bytes())
        self.assertEqual(missing["nextGaps"], [dict(product="Item-A", date="2026-01-22", row=5, column="B",
                                                  field="NetVariableCost", reason="missing_cost")])
        self.assertIsNone(missing["items"][0]["current"]["contribution"])
        self.assertNotEqual(good["followupReceipt"], missing["followupReceipt"])
        self.assertEqual(self.ok("evidence", proof, original)["receipt"], baseline["receipt"])
