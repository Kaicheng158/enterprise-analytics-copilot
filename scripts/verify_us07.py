"""US-07 frozen synthetic matrix. Never connect to the UAT application."""

import argparse
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import time
from unittest.mock import patch

from pydantic import ValidationError

from backend.synthesis.models import SynthesisFailure
from scripts.migrate import connect_kwargs
from tests.dataset_fixtures import workbook
from tests.db.test_pv2_04f_integration import PV204FIntegrationDatabaseTests as Fixture


def rows_for(size):
    rows = [["region", "revenue", "date"]]
    for i in range(24):
        day = f"{2024+i//12}-{1+i%12:02}-01"
        rows.append(["East", str(500 if i == 23 else 1000 + i*10), day])
        rows.append(["West", str(800 + i*5), day])
    return rows[:1+size] if size in (32, 33) else rows


def expected(rows, size):
    amounts = Counter()
    for region, amount, day in rows[1:]:
        if size in (24, 72):
            amounts[(day,)] += Decimal(amount)
        if size != 24:
            amounts[(day, region)] += Decimal(amount)
    assert len(amounts) == size
    return amounts


def task(test, fmt, size, rows):
    h = test.harness
    blob = workbook(rows) if fmt == "xlsx" else (
        "\n".join(",".join(r) for r in rows) + "\n").encode()
    rev = h.upload(key="us07-synthetic-upload", source=blob, metadata=h.metadata(
        "sales." + fmt, "Sales", [
            dict(name="region", kind="text", required=True),
            dict(name="revenue", kind="money", required=True, unit="USD"),
            dict(name="date", kind="date", required=True),
        ]))
    operations = []
    for fields in (["date"], ["date", "region"]):
        if size != 72 and (size == 24) != (len(fields) == 1):
            continue
        operations.append(dict(
            operation_id="total" if len(fields) == 1 else "detail",
            tool_name="aggregate_dataset_revision",
            arguments=dict(group_by=fields, limit=100, aggregations=[
                dict(result_id="revenue", function="sum", field="revenue")])))
    agent, planner, executor, _, store, queue = h.stack()
    created = agent.submit(h.request(rev, operations), idempotency_key="us07-synthetic-task")
    key = created.execution.execution_id
    assert queue.run_once(worker_id="us07-worker").outcome == "completed"
    evidence = store.list_receipts(key)
    assert len(evidence) == len(operations)+1 and len(executor.calls) == len(operations)
    return test.service(agent, planner, store), key, evidence, executor, rev


def judge(response, mode, rows, size, receipts, rev):
    amounts = expected(rows, size)
    over = size > 32
    wanted = dict(short_answer="short_answer", full_report="full_report",
                  auto="full_report", chart="short_answer" if over else "answer_with_chart")
    assert response.mode == wanted[mode], "mode"
    trace = response.trace
    assert trace.dataset_revision_id == rev.dataset_revision_id
    assert trace.normalized_sha256 == rev.normalized_sha256
    assert [(r.step_id, r.input_sha256, r.output_sha256) for r in trace.receipts] == [
        (r.step_id, r.input_sha256, r.output_sha256) for r in receipts]
    calc = {c.calculation_id: c for c in response.calculations}
    assert len(calc) == len(response.calculations) == size
    by_key = {}
    for identifier, c in calc.items():
        k = tuple(d.value for d in c.dimensions)
        assert tuple(d.key for d in c.dimensions) == ("date", "region")[:len(k)]
        assert k in amounts and Decimal(c.value.value) == amounts[k] and c.value.unit == "USD"
        assert c.parameters_sha256 in {r.output["parameters_sha256"] for r in receipts[:-1]}
        assert c.sources and all(s in trace.sources and s.normalized_sha256 == rev.normalized_sha256
                                 and s.dataset_revision_id == rev.dataset_revision_id
                                 and (s.row_start, s.row_end) == (2, len(rows)) for s in c.sources)
        by_key[k] = identifier
    assert by_key.keys() == amounts.keys()
    cited = []
    for claim in response.answer.claims:
        if claim.kind == "fact":
            for ref in claim.value_references:
                assert ref.value == calc[ref.calculation_id].value.value and ref.unit == "USD"
                cited.append(ref.calculation_id)
    recent = sorted({k[0] for k in amounts})[-2:]
    assert all(by_key[k] in cited for k in amounts if k[0] in recent), "missing_recent"
    assert Counter(cited) == Counter(calc.keys()), "fact_coverage"
    assert ("chart_capacity_exceeded" in response.answer.limitations) == (
        over and mode != "short_answer"), "notice"
    if mode == "short_answer" or over:
        assert not response.charts
    else:
        chart, = response.charts
        series, = chart.series
        assert chart.chart_type == ("line" if size == 24 else "bar")
        assert len(series.values) == len(series.calculation_ids) == len(chart.category_labels) == size
        assert set(series.calculation_ids) == calc.keys()
        for label, value, identifier in zip(chart.category_labels, series.values,
                                            series.calculation_ids, strict=True):
            point = calc[identifier]
            assert value == point.value.value
            assert label == " | ".join(f"{d.key}={d.value}" for d in point.dimensions)
            assert all(source in chart.sources for source in point.sources)
    if mode in ("auto", "full_report"):
        report = response.report
        assert report.sources == trace.sources and len(report.sections) <= 8
        assert all(any(claim.text in section.body and section.source_indexes
                       for section in report.sections) for claim in response.answer.claims)
        if over:
            assert any("chart_capacity_exceeded" in section.body for section in report.sections)
    else:
        assert response.report is None


def run_case(test, fmt, size, record):
    rows = rows_for(size)
    service, key, receipts, executor, rev = task(test, fmt, size, rows)
    last = None
    for mode in ("short_answer", "full_report", "chart", "auto"):
        def check():
            nonlocal last
            request = test.synth_request(key, mode=mode, language="zh",
                                         question="请核对最近两个月和全部月份的销售额。")
            with patch.object(service, "_charts", wraps=service._charts) as chart:
                response = service.synthesize(request)
                last = response
                service.authorize_read(response)
                service.authorize_read(response)
                judge(response, mode, rows, size, receipts, rev)
                if mode == "short_answer":
                    chart.assert_not_called()
                assert service._store.list_receipts(key) == receipts
                assert len(executor.calls) == len(receipts)-1
                with test.harness.connections() as conn:
                    assert conn.execute("SELECT count(*) FROM agent_runtime.executions").fetchone()[0] == 1
        record(fmt, size, mode, check)
    if size == 72:
        h = test.harness

        def reject_publish():
            service._before_publish = lambda: h.authorization.revoke_project(h.owner, h.project.project_id)
            with test.assertRaisesRegex(SynthesisFailure, "synthesis_not_authorized"):
                service.synthesize(test.synth_request(key, mode="full_report"))

        def reject_read():
            assert last is not None, "no_publication"
            with test.assertRaisesRegex(SynthesisFailure, "synthesis_not_authorized"):
                service.authorize_read(last)
        record(fmt, size, "revoke_publish", reject_publish)
        record(fmt, size, "revoke_read", reject_read)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not __debug__ or connect_kwargs()["host"] not in ("localhost", "127.0.0.1", "::1"):
        raise RuntimeError("Local test database and assertions required")
    passed = 0
    with args.output.open("x") as log:
        def record(fmt, size, mode, check):
            nonlocal passed
            begin = time.monotonic()
            outcome = "pass"
            try:
                check()
            except ValidationError as exc:
                error = exc.errors(include_input=False)[0]
                outcome = "schema_" + str(error["loc"][0]) + "_" + error["type"]
            except AssertionError as exc:
                outcome = str(exc) if str(exc) in {
                    "mode", "missing_recent", "fact_coverage", "notice", "no_publication"
                } else "invariant"
            except Exception as exc:
                outcome = type(exc).__name__
            passed += int(outcome == "pass")
            print(json.dumps(dict(fmt=fmt, size=size, mode=mode, outcome=outcome,
                                  seconds=round(time.monotonic()-begin, 4))), file=log, flush=True)
        Fixture.setUpClass()
        try:
            for fmt in ("csv", "xlsx"):
                for size in (24, 32, 33, 48, 72):
                    test = Fixture("runTest")
                    try:
                        test.setUp()
                        run_case(test, fmt, size, record)
                    finally:
                        test.doCleanups()
        finally:
            Fixture.tearDownClass()
    print(f"{passed}/44")
    raise SystemExit(int(passed != 44))


if __name__ == "__main__":
    main()
