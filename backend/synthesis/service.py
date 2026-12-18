"""Trusted synthesis over completed, authorized and receipt-backed Agent results."""

from __future__ import annotations

from collections import defaultdict
import re
from typing import Callable

from backend.datasets.analysis_models import DatasetSourceSpan, DatasetToolResult
from backend.planning.checkpoint_store import ReceiptConflict, canonical_json_sha256
from backend.product_facade.models import (
    AnalysisReportV1,
    AnalysisSourceReference,
    CalculationValue,
    ChartSeries,
    ChartSpecV1,
    ReportSection,
)

from .models import (
    CalculationDimensionV2,
    ReceiptReferenceV1,
    ResultSynthesizer,
    SynthesisFailure,
    SynthesisTraceV1,
    TrustedAnswerV1,
    TrustedCalculationV2,
    TrustedSynthesisRequestV1,
    TrustedSynthesisResponseV1,
    TrustedSynthesisSettings,
)
from .validator import TrustedResultValidator


SERIES_CAPACITY = 32  # ChartSeries.calculation_ids in verified-chart-v1
SAFE_ID = re.compile(r"[^a-z0-9_]+")
NUMERIC_KINDS = frozenset({"decimal", "integer"})


def _source(source: DatasetSourceSpan) -> AnalysisSourceReference:
    return AnalysisSourceReference(
        project_id=source.project_id,
        dataset_revision_id=source.dataset_revision_id,
        asset_revision_id=source.asset_revision_id,
        table_index=source.table_index,
        sheet=source.sheet,
        row_start=source.row_start,
        row_end=source.row_end,
        columns=source.columns,
        normalized_sha256=source.normalized_sha256,
    )


def _unique_sources(items):
    result = []
    seen = set()
    for item in items:
        key = canonical_json_sha256(item.model_dump(mode="json"))
        if key not in seen:
            seen.add(key)
            result.append(item)
    return tuple(result)


def _safe_calculation_id(operation_index: int, row_index: int, measure_key: str) -> str:
    key = SAFE_ID.sub("_", measure_key.lower()).strip("_") or "value"
    return f"c{operation_index}_{row_index}_{key}"[:64]


class TrustedResultSynthesisService:
    """Create presentation artifacts without recalculating verified tool output."""

    def __init__(
        self,
        agent_runtime,
        checkpoint_store,
        analysis_runtime,
        synthesizer: ResultSynthesizer,
        *,
        settings: TrustedSynthesisSettings | None = None,
        validator: TrustedResultValidator | None = None,
        before_publish: Callable[[], None] | None = None,
    ):
        self.settings = settings or TrustedSynthesisSettings()
        if not self.settings.enabled:
            raise ValueError("trusted_result_synthesis_disabled")
        self._agent = agent_runtime
        self._store = checkpoint_store
        self._analysis = analysis_runtime
        self._synthesizer = synthesizer
        self._validator = validator or TrustedResultValidator()
        self._before_publish = before_publish

    def synthesize(self, request: TrustedSynthesisRequestV1) -> TrustedSynthesisResponseV1:
        context, trace, calculations = self._evidence(request.task_id)
        draft = self._synthesizer.synthesize(request, calculations)
        mode, charts, notice = self._delivery(request.output_mode, calculations)
        summary = draft.summary
        limitations = draft.limitations
        if notice:
            limitations += (notice,)
            summary += (
                " 图表无法完整展示，已保留全部计算引用。"
                if request.language == "zh"
                else " Chart omitted because it cannot show all results. Calculation references retained."
            )
        if len(summary) > 2000 or len(limitations) > 32:
            raise SynthesisFailure("synthesis_answer_capacity_exceeded")
        answer = TrustedAnswerV1(summary=summary, claims=draft.claims, limitations=limitations)
        self._validator.validate_claims(answer, calculations)
        response = TrustedSynthesisResponseV1(
            requested_mode=request.output_mode,
            mode=mode,
            answer=answer,
            calculations=calculations,
            charts=charts,
            report=self._report(answer, trace.sources, calculations) if mode == "full_report" else None,
            trace=trace,
        )
        self._validator.validate(response)
        if self._before_publish is not None:
            self._before_publish()
        self._recheck(response, context)
        return response

    def authorize_read(self, response: TrustedSynthesisResponseV1) -> None:
        self._recheck(response)

    def _recheck(self, response, original_context=None):
        context, trace, calculations = self._evidence(response.trace.task_id)
        if original_context is not None and context != original_context:
            raise SynthesisFailure("synthesis_authorization_changed")
        if response.trace != trace or response.calculations != calculations:
            raise SynthesisFailure("synthesis_evidence_changed")
        self._validator.validate(response)
        mode, charts, notice = self._delivery(response.requested_mode, calculations)
        notices = tuple(code for code in response.answer.limitations if code.startswith("chart_"))
        if (
            mode != response.mode
            or charts != response.charts
            or notices != ((notice,) if notice else ())
        ):
            raise SynthesisFailure("synthesis_delivery_changed")
        report = (
            self._report(response.answer, trace.sources, calculations)
            if mode == "full_report"
            else None
        )
        if report != response.report:
            raise SynthesisFailure("synthesis_report_changed")

    def _evidence(self, task_id):
        task = self._task(task_id)
        result = task.result
        context = self._binding_context(result.binding)
        execution = self._store.get_execution(task_id)
        if execution.status != "completed":
            raise SynthesisFailure("synthesis_task_not_completed")
        plan = execution.plan
        if (
            task.task_id != task_id
            or execution.execution_id != task_id
            or task.state_version != execution.state_version
            or result.plan_id != plan.plan_id
        ):
            raise SynthesisFailure("synthesis_task_changed")
        if (
            context.authorization_version != plan.authorization_version
            or not context.project_id == result.project_id == plan.project_id
        ):
            raise SynthesisFailure("synthesis_authorization_changed")
        if (
            not context.binding == result.binding == plan.binding
            or not context.normalized_sha256 == result.normalized_sha256 == plan.normalized_sha256
        ):
            raise SynthesisFailure("synthesis_dataset_changed")
        receipts = self._verified_receipts(task_id, result, execution)
        for tool in result.results:
            for item in (tool, *tool.sources):
                if (
                    item.project_id != context.project_id
                    or item.asset_id != context.binding.asset_id
                    or item.asset_revision_id != context.binding.asset_revision_id
                    or item.dataset_revision_id != context.binding.dataset_revision_id
                ):
                    raise SynthesisFailure("synthesis_source_invalid")
            if any(s.normalized_sha256 != context.normalized_sha256 for s in tool.sources):
                raise SynthesisFailure("synthesis_source_invalid")
        calculations = self._calculations(result.results)
        trace = SynthesisTraceV1(
            task_id=task_id,
            project_id=result.project_id,
            dataset_revision_id=result.binding.dataset_revision_id,
            normalized_sha256=result.normalized_sha256,
            plan_id=result.plan_id,
            plan_sha256=execution.plan_sha256,
            state_version=execution.state_version,
            receipts=receipts,
            sources=_unique_sources(s for c in calculations for s in c.sources),
        )
        return context, trace, calculations

    def _task(self, task_id):
        try:
            task = self._agent.get(task_id)
        except Exception:
            raise SynthesisFailure("synthesis_not_authorized") from None
        if task.status != "completed" or task.result is None:
            code = (
                "synthesis_reconciliation_required"
                if task.status == "needs_reconciliation"
                else "synthesis_task_not_completed"
            )
            raise SynthesisFailure(code)
        if task.result.status != "completed":
            raise SynthesisFailure("synthesis_result_not_publishable")
        return task

    def _binding_context(self, binding):
        try:
            return self._analysis.binding_context(binding)
        except Exception:
            raise SynthesisFailure("synthesis_not_authorized") from None

    def _verified_receipts(self, task_id, result, execution):
        try:
            receipts = self._store.list_receipts(task_id)
        except ReceiptConflict:
            raise SynthesisFailure("synthesis_receipt_integrity_invalid") from None
        except Exception:
            raise SynthesisFailure("synthesis_receipt_unavailable") from None
        if not receipts or any(item.status != "succeeded" for item in receipts):
            raise SynthesisFailure("synthesis_receipt_incomplete")
        expected_steps = tuple(step.step_id for step in execution.plan.steps)
        if tuple(item.step_id for item in receipts) != expected_steps:
            raise SynthesisFailure("synthesis_receipt_sequence_mismatch")
        outputs = (*result.results, result)
        if len(outputs) != len(receipts):
            raise SynthesisFailure("synthesis_receipt_sequence_mismatch")
        for step, receipt, output in zip(execution.plan.steps, receipts, outputs, strict=True):
            if step.kind == "tool":
                action, payload = step.tool_call.name, step.tool_call.arguments
            else:
                action = step.computation.operation
                payload = step.computation.model_dump(mode="json")
            if (
                receipt.execution_id != task_id
                or receipt.action_name != action
                or receipt.input_sha256 != canonical_json_sha256(payload)
            ):
                raise SynthesisFailure("synthesis_receipt_input_mismatch")
            if canonical_json_sha256(receipt.output) != receipt.output_sha256:
                raise SynthesisFailure("synthesis_receipt_hash_mismatch")
            if canonical_json_sha256(output.model_dump(mode="json")) != receipt.output_sha256:
                raise SynthesisFailure(
                    "synthesis_final_result_mismatch"
                    if step.kind == "compute"
                    else "synthesis_tool_result_mismatch"
                )
        return tuple(
            ReceiptReferenceV1(
                step_id=item.step_id,
                action_name=item.action_name,
                input_sha256=item.input_sha256,
                output_sha256=item.output_sha256,
                tool_call_id=item.tool_call_id,
            )
            for item in receipts
        )

    def _calculations(self, results: tuple[DatasetToolResult, ...]):
        calculations = []
        for operation_index, result in enumerate(results, 1):
            sources = _unique_sources(_source(item) for item in result.sources)
            limitation_codes = tuple(
                dict.fromkeys(item.code for item in result.findings if item.severity == "limitation")
            )
            for row_index, row in enumerate(result.rows, 1):
                dimensions = tuple(
                    CalculationDimensionV2(
                        key=item.key,
                        is_date=item.result.kind == "date",
                        value=item.result.value if item.result.value is not None else "[null]",
                    )
                    for item in row.dimensions
                )
                for measure in row.measures:
                    if measure.result.kind not in NUMERIC_KINDS and measure.result.kind != "null":
                        continue
                    value = (
                        None
                        if measure.result.value is None
                        else CalculationValue(
                            value=measure.result.value,
                            unit=measure.result.unit
                            or ("count" if measure.result.kind == "integer" else "number"),
                        )
                    )
                    calculations.append(
                        TrustedCalculationV2(
                            calculation_id=_safe_calculation_id(
                                operation_index, row_index, measure.key
                            ),
                            operation=result.operation,
                            label=re.sub(r"_(?![0-9])", " ", measure.key),
                            value=value,
                            dimensions=dimensions,
                            parameters_sha256=result.parameters_sha256,
                            sources=sources,
                            limitation_codes=limitation_codes,
                        )
                    )
        if not calculations or len(calculations) > self.settings.max_calculations:
            raise SynthesisFailure("synthesis_calculation_limit")
        return tuple(calculations)

    @staticmethod
    def _dimension_label(calculation):
        return " | ".join(f"{item.key}={item.value}" for item in calculation.dimensions)

    def _delivery(self, requested, calculations):
        if requested == "short_answer":
            return "short_answer", (), None
        charts, notice = self._charts(calculations)
        if requested == "chart" and not charts and not notice:
            raise SynthesisFailure("synthesis_chart_unavailable")
        if requested == "full_report" or (requested == "auto" and len(calculations) >= 6):
            return "full_report", charts, notice
        return ("answer_with_chart" if charts else "short_answer"), charts, notice

    def _charts(self, calculations):
        groups = defaultdict(list)
        tables = defaultdict(list)
        for c in calculations:
            if c.value is not None:
                groups[(c.parameters_sha256, c.label, c.value.unit)].append(c)
        plans = []
        for (_, label, unit), items in groups.items():
            if len(items) > SERIES_CAPACITY:
                return (), "chart_capacity_exceeded"
            categories = [self._dimension_label(c) for c in items]
            if len(items) < 2 or not all(categories) or len(set(categories)) != len(items):
                tables[unit].extend(items)
                continue
            line = all(len(c.dimensions) == 1 and c.period for c in items)
            if line:
                items.sort(key=lambda c: c.period)
            plans.append(("line" if line else "bar", label, items))
        for unit, items in tables.items():
            if len(items) > SERIES_CAPACITY:
                return (), "chart_capacity_exceeded"
            if len(items) == 1 and not plans and len(tables) == 1:
                return (), None
            plans.append(("table", unit, items))
        if len(plans) > self.settings.max_charts:
            return (), "chart_count_exceeded"
        charts = []
        for kind, label, items in plans:
            sources = _unique_sources(source for c in items for source in c.sources)
            if len(sources) > 32 or len(label) > 120:
                return (), "chart_capacity_exceeded"
            charts.append(
                ChartSpecV1(
                    chart_type=kind,
                    title="Verified calculations" if kind == "table" else label.title(),
                    category_labels=tuple(
                        (
                            f"{c.label} ({c.calculation_id})"
                            if kind == "table"
                            else self._dimension_label(c)
                        )
                        for c in items
                    ),
                    series=(
                        ChartSeries(
                            label=label,
                            values=tuple(c.value.value for c in items),
                            calculation_ids=tuple(c.calculation_id for c in items),
                        ),
                    ),
                    sources=sources,
                )
            )
        return tuple(charts), None

    def _report(self, answer, sources, calculations):
        by_id = {c.calculation_id: c for c in calculations}
        indexes = {source: i for i, source in enumerate(sources)}
        sections = []
        lines = []
        used = set()

        def flush():
            sections.append(
                ReportSection(
                    heading=f"Finding {len(sections)+1}" if used else "Notes",
                    body="\n".join(lines),
                    source_indexes=tuple(sorted(used)),
                )
            )
            lines.clear()
            used.clear()

        for claim in answer.claims:
            refs = {
                indexes[s] for ref in claim.value_references for s in by_id[ref.calculation_id].sources
            }
            if len(refs) > 32:
                raise SynthesisFailure("synthesis_report_capacity_exceeded")
            if len("\n".join([*lines, claim.text])) > 4000 or len(used | refs) > 32:
                flush()
            lines.append(claim.text)
            used.update(refs)
        if answer.limitations:
            notes = "; ".join(answer.limitations)
            if len(notes) > 4000:
                raise SynthesisFailure("synthesis_report_capacity_exceeded")
            if len("\n".join([*lines, notes])) > 4000:
                flush()
            lines.append(notes)
        flush()
        if len(sections) > self.settings.max_report_sections:
            raise SynthesisFailure("synthesis_report_capacity_exceeded")
        return AnalysisReportV1(
            title="Trusted dataset analysis report",
            summary=answer.summary,
            sections=tuple(sections),
            sources=sources,
        )


__all__ = ["TrustedResultSynthesisService"]
