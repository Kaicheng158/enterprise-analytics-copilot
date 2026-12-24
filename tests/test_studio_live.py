"""Studio contract tests use a recording transport. They are not provider evaluations."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException

from backend.local_tables import engine, live_studio as studio
from backend.local_tables.live_budget import StudioBudget, create
from backend.local_tables.live_evidence import catalog, execute
from backend.local_tables.reader import Stop
from backend.local_tables.slides import export
from scripts.verify_table_brief import workbook


def fixture(path):
    price = [["Date", "Product", "Quantity", "ListPrice", "Discount", "MaterialCost"]]
    drivers = [["Date", "Product", "Quantity", "Users", "ConversionRate", "Frequency", "UnitsPerOrder"]]
    for year in (2024, 2025):
        for month in range(1, 13):
            for i, product in enumerate(("A", "B", "C"), 1):
                day = f"{year}-{month:02}-01"
                price.append([day, product, i*10, 60-i*10, "0.1", i*7])
                drivers.append([day, product, i*10, i*100, "0.1", 1, 1])
    workbook(path, [price, drivers])
    return engine.analyze(path, [0, 1], lambda *_: None)


PLAN = dict(task="compare", metric="units", by="item", order="high",
            drivers=True, decision=True, checks=["profit", "driver_audience"])
QUESTION = "Which product leads demand, what helps explain it and which should we invest in?"


class StudioLiveTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.result = fixture(root / "secret.xlsx")
        self.profile = SimpleNamespace(root=root, signing="test-only")
        path = root / "permit" / "ledger"
        create(path, root, int(time.time())+600, owner=studio.owner_tag(self.profile, "owner"))
        self.budget = StudioBudget(path, root)
        self.service = studio.StudioLive(self.budget, studio.DeepSeekPlannerSettings(enabled=True, api_key="test"))
        self.proposal = PLAN
        self.calls = []
        mock = patch.object(studio, "build_opener", return_value=SimpleNamespace(open=self.send))
        mock.start()
        self.addCleanup(mock.stop)

    def send(self, request, timeout):
        self.calls.append(json.loads(request.data))
        self.assertEqual(request.full_url, studio.ENDPOINT)
        self.assertEqual(timeout, 30)
        choice = dict(finish_reason="stop", message=dict(role="assistant", content=json.dumps(self.proposal)))
        data = dict(model="deepseek-flash", id="contract", choices=[choice],
                    usage=dict(prompt_tokens=50, completion_tokens=41, total_tokens=91))
        return io.BytesIO(json.dumps(data).encode())

    def ask(self, text=QUESTION, recheck=lambda: None):
        return self.service.ask(self.result, text, "1"*64, recheck)

    def test_minimal_payload_account_binding_and_local_contrasts(self):
        self.assertTrue(self.service.allows(self.profile, "owner"))
        self.assertFalse(self.service.allows(self.profile, "another"))
        self.result["panels"].append(dict(metric="private_header", by="item", rows=[]))
        self.result["panels"].append(dict(metric="sales", by="secret_customer_group", rows=[]))
        self.result["sources"][0]["note"] = "never-share-raw-values"
        self.assertEqual(self.result["rows"], 144)
        with patch.object(studio, "investigate_brief", side_effect=AssertionError):
            answer = self.ask()
            self.assertEqual(answer, self.ask())
        self.assertEqual(self.service.status(), dict(status="ready", remaining=7))
        self.assertEqual(len(self.calls), 1)
        payload, = self.calls
        self.assertEqual(payload["messages"][0], dict(role="system", content=studio.PROMPT))
        self.assertEqual(len(payload["messages"]), 2)
        outbound = json.loads(payload["messages"][1]["content"])
        self.assertEqual(outbound, dict(question=QUESTION, catalog=catalog(self.result)))
        for hidden in ("secret", "private_header", "never-share", "10560", "secret_customer_group"):
            self.assertNotIn(hidden, json.dumps(payload))
        self.assertNotIn(QUESTION, self.budget.path.read_text())
        self.assertEqual(answer["planning"]["provider"], "deepseek")
        self.assertIn("C (720.00)", answer["insights"][0][0])
        self.assertIn("300.00", answer["insights"][2][0])
        self.assertIn("10560.00 for B", answer["insights"][-1][0])
        self.assertTrue(export([dict(text=QUESTION, report=answer)], "synthetic").startswith(b"PK"))

    def test_scope_does_not_consume_ordinary_words(self):
        for question in ("Which product has highest margin in this dataset?", "Help decide our market priority.",
                         "What is the next product development decision?"):
            self.assertTrue(execute(self.result, question, PLAN)["insights"])
        for q in ("March 2025", "last quarter", "今年", "exclude B", "only in 2023", "上个月"):
            with self.assertRaisesRegex(Stop, "live_scope"):
                execute(self.result, q, PLAN)

    def test_bad_or_injected_plan_is_not_retried(self):
        for item in (dict(PLAN, by="unsupported"), dict(PLAN, metric="imaginary"),
                     dict(PLAN, checks=["private"]), dict(PLAN, sql="select"), dict(PLAN, drivers=1)):
            self.assertEqual(studio.validate(json.dumps(item), catalog(self.result))["task"], "invalid")
        dup = '{"task":"compare",' + json.dumps(PLAN)[1:]
        self.assertEqual(studio.validate(dup, catalog(self.result))["task"], "invalid")
        self.proposal = dict(PLAN, free_text="do-not-store")
        for _ in range(2):
            with self.assertRaisesRegex(Stop, "live_plan"):
                self.ask()
        self.assertNotIn("do-not-store", self.budget.path.read_text())
        self.assertEqual(len(self.calls), 1)

    def test_missing_truncated_tied_and_unreconciled_evidence(self):
        units = next(p for p in self.result["panels"] if (p["metric"], p["by"]) == ("units", "item"))
        units["groups"] += 1
        with self.assertRaisesRegex(Stop, "live_fields"):
            self.ask()
        units["groups"] -= 1
        self.result["issues"]["volume_gap"] = 1
        self.assertNotIn("300.00", str(self.ask()["insights"]))
        units["rows"][1][1] = units["rows"][0][1]
        self.assertIn("并列", str(execute(self.result, QUESTION, PLAN)["insights"]))
        units["rows"][0][1] = None
        with self.assertRaisesRegex(Stop, "live_fields"):
            execute(self.result, QUESTION, PLAN)

    def test_expired_revision_before_reservation_and_after_send(self):
        def expire_at(index):
            seen = []
            def check():
                seen.append(1)
                if len(seen) == index:
                    raise HTTPException(409, "changed")
            return check
        for index, calls in [(2, 0), (3, 1)]:
            with self.assertRaises(HTTPException):
                self.ask(recheck=expire_at(index))
            self.assertEqual(len(self.calls), calls)
            self.assertEqual(self.budget.remaining(), 8-calls)

    def test_decline_no_fallback_and_specialist(self):
        self.proposal = dict(task="scope", metric="none", by="none", order="high",
                             checks=[], drivers=False, decision=False)
        with self.assertRaisesRegex(Stop, "live_scope"):
            self.ask()
        self.proposal = dict(self.proposal, task="local")
        with patch.object(studio, "investigate_brief", return_value={}) as specialist:
            self.ask("Forecast")
            self.assertIsNone(specialist.call_args.kwargs["planner"])

    def test_trend_and_alternate_goal(self):
        self.proposal = dict(PLAN, metric="profit", checks=["units"], drivers=False)
        answer = self.ask("按利润排序并检查销量")
        self.assertIn("B (10560.00)", answer["insights"][0][0])
        self.assertIn("720.00 for C", answer["insights"][-1][0])
        self.proposal = dict(PLAN, task="trend", by="month", drivers=False, decision=False)
        answer = self.ask("按月看销量变化")
        self.assertIn("2024-01", answer["insights"][0][0])

    def test_no_key_no_send(self):
        self.service.credentials = None
        self.assertEqual(self.service.status()["status"], "live_off")
        with self.assertRaisesRegex(Stop, "live_off"):
            self.ask()
        self.assertFalse(self.calls)
