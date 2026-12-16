"""Supplementary monthly brief controls in a fresh disposable authorization database."""

import unittest
from unittest.mock import patch
from uuid import uuid4
from scripts import verify_monthly_brief as runner
from backend.product_facade.brief import BriefService
from scripts.monthly_diagnostics import check
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime


class MonthlyControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.migrate import connect_kwargs

        if connect_kwargs()["host"] not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("local PostgreSQL required")
        runner.H.setUpClass()
        cls.addClassCleanup(runner.H.doClassCleanups)

    def setUp(self):
        self.h = runner.H("runTest")
        self.addCleanup(self.h.doCleanups)
        runner.setup(self.h)

    def tearDown(self):
        import json

        print(
            "monthly_trace", self._testMethodName, json.dumps(self.h.events), flush=True
        )

    def prepare(self):
        self.rows = runner.data["sample"]("extra", 1, 0)
        self.pid, self.rev, self.path, self.headers = runner.endpoint(
            self.h, self.rows, "csv"
        )

    def post(self, q="销售额环比", **fields):
        return self.h.client.post(
            self.path, payload={"question": q, **fields}, headers=self.headers
        )

    def test_boundaries(self):
        columns = [
            dict(name="month", kind="date", required=True),
            dict(name="sales", kind="money", unit="USD", required=True),
        ]
        for n in (24, 32, 33, 48):
            for fmt in ("csv", "xlsx"):
                with self.subTest(n=n, fmt=fmt):
                    rows = [["month", "sales"]] + [
                        [f"{2018+i//12}-{i%12+1:02d}-01", f"{i}.00"]
                        for i in reversed(range(n))
                    ]
                    _, rev, self.path, self.headers = runner.endpoint(
                        self.h, rows, fmt, columns
                    )
                    task = check(self.post(), (200,), "submit")["task_id"]
                    report = check(
                        self.h.client.get(self.path + "/" + task), (200,), "status"
                    )["report"]
                    self.assertEqual(report["coverage"], n)
                    self.assertEqual(report["revision_id"], rev)
                    self.assertEqual(report["amounts"], [f"{n-2}.00", f"{n-1}.00"])
                    self.assertEqual(report["months"], [rows[i][0][:7] for i in (2, 1)])
                    self.assertEqual(report["source_rows"], [[3], [2]])
                    self.assertEqual(len(report["receipts"]), 2)
        self.assertEqual(
            runner.observe(self.h), dict(jobs=8, bindings=8, tools=8, receipts=16)
        )

    def test_confirmation_must_match_exact_question_key_context_and_expiry(self):
        self.prepare()
        question = "全部月份销售额趋势"
        choice = self.post(question).json()
        self.assertEqual(choice["status"], "confirm")
        token = choice["confirmation"]
        for q, t in [
            (question, token[:-1] + ("1" if token[-1] == "0" else "0")),
            ("销售额趋势", token),
            ("销售额环比", token),
        ]:
            self.assertEqual(self.post(q, confirmation=t).status_code, 409)
        with patch("backend.product_facade.brief.time") as clock:
            clock.time.return_value = int(token.split(".")[0])
            self.assertEqual(self.post(question, confirmation=token).status_code, 409)
        old = self.headers["Idempotency-Key"]
        self.headers["Idempotency-Key"] = str(uuid4())
        self.assertEqual(self.post(question, confirmation=token).status_code, 409)
        self.headers["Idempotency-Key"] = old
        new = runner.upload(
            self.h, self.pid, runner.data["sample"]("other", 1, 0), "csv"
        )
        self.path = self.path.replace(self.rev, new)
        self.assertEqual(self.post(question, confirmation=token).status_code, 409)
        self.assertFalse(any(runner.observe(self.h).values()))

    def test_csrf_origin_injected_tool_and_missing_cookie(self):
        self.prepare()
        h = self.h
        q = {"question": "销售额环比"}
        self.assertEqual(
            h.client.post(
                self.path, payload=q, headers=self.headers, include_origin=False
            ).status_code,
            403,
        )
        self.assertEqual(
            h.client.post(
                self.path,
                payload=q,
                headers={**self.headers, "X-CSRF-Token": "invalid"},
            ).status_code,
            403,
        )
        self.assertEqual(self.post(tool="other").status_code, 422)
        self.assertEqual(runner.AsgiClient(h.app).get(self.path).status_code, 401)
        self.assertFalse(any(runner.observe(h).values()))

    def test_dispatch_only_claims_submitted_task_and_expired_revision_cannot_reopen(
        self,
    ):
        self.prepare()
        with patch.object(BriefService, "run", return_value=None):
            pending = self.post().json()["task_id"]
        self.headers["Idempotency-Key"] = str(uuid4())
        task = self.post().json()["task_id"]
        self.assertNotEqual(task, pending)
        self.assertEqual(
            self.h.client.get(self.path + "/" + pending).json()["status"], "queued"
        )
        self.assertEqual(
            self.h.client.get(self.path + "/" + task).json()["status"], "completed"
        )
        with self.h.connections() as c, c.transaction():
            c.execute(
                "UPDATE dataset_store.assets SET state='expired' WHERE project_id=%s",
                (self.pid,),
            )
        self.assertIn(self.h.client.get(self.path + "/" + task).status_code, (404, 409))
        self.assertIn(
            self.h.client.post(
                self.path + "/" + pending + "/resume", headers=self.headers, payload={}
            ).status_code,
            (404, 409),
        )
        self.assertEqual(runner.observe(self.h)["tools"], 1)

    def test_validly_receipted_incorrect_amount_cannot_publish(self):
        self.prepare()
        original = AuthorizedDatasetAnalysisRuntime.aggregate

        def wrong(runtime, request):
            result = original(runtime, request)
            row = result.rows[0]
            cell = row.measures[0]
            corrupted = cell.model_copy(
                update={"result": cell.result.model_copy(update={"value": "0.01"})}
            )
            return result.model_copy(
                update={
                    "rows": (
                        row.model_copy(update={"measures": (corrupted,)}),
                        *result.rows[1:],
                    )
                }
            )

        with patch.object(AuthorizedDatasetAnalysisRuntime, "aggregate", wrong):
            task = self.post().json()["task_id"]
        self.assertEqual(runner.observe(self.h)["receipts"], 2)
        response = self.h.client.get(self.path + "/" + task)
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("report", response.json())

    def test_same_input_reopens_without_another_execution(self):
        self.prepare()
        task = self.post().json()["task_id"]
        self.assertEqual(self.post().json()["task_id"], task)
        self.assertEqual(self.h.client.get(self.path).json()["task_id"], task)
        with self.h.connections() as c:
            plan = c.execute(
                "SELECT plan_json::text FROM agent_runtime.executions WHERE execution_id=%s",
                (task,),
            ).fetchone()[0]
        self.assertNotIn("销售额环比", plan)
        self.assertEqual(
            runner.observe(self.h), dict(jobs=1, bindings=1, tools=1, receipts=2)
        )
