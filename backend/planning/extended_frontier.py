"""Mock-only, server-scoped regional revenue analysis over the existing worker."""
from hashlib import sha256
from typing import Literal

from backend.product_facade.models import ProductContract
from backend.tools.dataset_analysis import DATASET_ANALYSIS_PRINCIPAL
from .checkpoint_store import canonical_json_sha256 as digest
from .deepseek_planner_adapter import DeepSeekPlannerSettings
from .dynamic_deepseek_adapter import GuardedDynamicOpener
from .dynamic_frontier_planner_v3 import ExecutableFrontierPlanner
from .dynamic_live_harness import DatasetSmokeController
from .dynamic_state import DynamicStateError, dynamic_plan_revision_sha256
from .dynamic_worker_runtime import DynamicWorkerSettingsV1
from .dynamic_worker_verified_terminal import VerifiedTerminalDynamicWorker
from .extended_frontier_store import ExtendedLedger, ExtendedState, ExtendedPolicy


class RevenueGoal(ProductContract):
    version: Literal["regional-revenue-v2"] = "regional-revenue-v2"
    direction: Literal["highest", "lowest"] = "highest"
    include_average: bool = True

    @property
    def question(self):
        metrics = "sum and average" if self.include_average else "sum"
        return (f"Rank regions by total revenue. For the single {self.direction} region "
                f"calculate the {metrics} of revenue, each in a separate aggregation "
                "filtered by the verified region. Stop once all requested results exist.")


class ExtendedPlanner(ExecutableFrontierPlanner):
    def __init__(self, *, goal, **kwargs):
        super().__init__(**kwargs)
        self.goal = goal

    def authorize(self, execution_id):
        context = super().authorize(execution_id)
        if self.state.shell(execution_id)["question_sha256"] != sha256(self.goal.question.encode()).hexdigest():
            raise DynamicStateError("extended_goal_changed")
        return context

    def call(self, *, phase, question, number, observation=None, references=()):
        if question != self.goal.question or number not in range(4):
            raise DynamicStateError("extended_goal_mismatch")
        draft, steps = super().call(phase=phase, question=question, number=number,
                                    observation=observation, references=references)
        if draft.action in {"blocked", "needs_clarification"}:
            return draft, steps
        if len(steps) > 1:
            raise DynamicStateError("extended_single_frontier")
        if number == 0:
            step = steps[0]
            args = step.arguments
            if (step.tool_name != "rank_dataset_revision" or args.get("table_index") != 1
                    or args.get("dimension") != "region" or args.get("measure") != "revenue"
                    or args.get("aggregation", "sum") != "sum" or args.get("limit") != 1
                    or args.get("direction", "highest") != self.goal.direction or args.get("filters")):
                raise DynamicStateError("extended_rank_scope")
            return draft, steps

        # The question fixes required outcomes, not the order of aggregate calls.
        remaining = {"sum", "average"} if self.goal.include_average else {"sum"}
        receipts = self.state.list_receipts(self.lease.execution_id)
        if (len(receipts) != number or tuple(r.step_id for r in receipts) != observation.completed_step_ids
                or any(r.status != "succeeded" or digest(r.output) != r.output_sha256
                       or len(r.output.get("rows", ())) != 1 for r in receipts)):
            raise DynamicStateError("extended_missing_proof")
        with self.state.connection_factory() as conn:
            history = self.state._revisions(conn, self.lease.execution_id)
        for receipt, plan in zip(receipts[1:], history[1:], strict=True):
            spec = plan.steps[0].arguments["aggregations"][0]
            cell = receipt.output["rows"][0]["measures"][0]
            if cell["key"] != spec["result_id"] or receipt.step_id != plan.steps[0].step_id:
                raise DynamicStateError("extended_metric_proof")
            metric = spec["function"]
            if metric not in remaining:
                raise DynamicStateError("extended_no_progress")
            remaining.remove(metric)
        if draft.action == "complete":
            if remaining:
                raise DynamicStateError("extended_premature_complete")
            return draft, steps
        if not remaining or number >= 3:
            raise DynamicStateError("extended_stop_required")
        step = steps[0]
        args = step.arguments
        if (step.tool_name != "aggregate_dataset_revision" or len(step.result_bindings) != 1
                or args.get("table_index") != 1 or args.get("group_by") or args.get("sort")
                or len(args.get("aggregations", [])) != 1 or len(args.get("filters", [])) != 1):
            raise DynamicStateError("extended_aggregate_scope")
        spec, condition = args["aggregations"][0], args["filters"][0]
        ref = step.result_bindings[0].reference
        if spec.get("function") not in remaining or spec.get("field") != "revenue":
            raise DynamicStateError("extended_metric_scope")
        if (ref.producer_step_id != receipts[0].step_id or ref.selector.key != "region"
                or ref.selector.section != "dimensions" or ref.selector.row_index != 0
                or ref.receipt_output_sha256 != receipts[0].output_sha256
                or condition.get("field") != "region" or condition.get("operator") != "eq"):
            raise DynamicStateError("extended_reference_scope")
        return draft, steps


class ExtendedController(DatasetSmokeController):
    def run(self, execution_id, *, question, **kwargs):
        if question != self.planner.goal.question:
            raise DynamicStateError("extended_goal_mismatch")
        return super().run(execution_id, question=question, **kwargs)

    def _references_for_revision(self, execution_id, revision):
        # Retain the verified producer across revisions. Control predecessors
        # never become data sources merely because they ran most recently.
        with self.state.connection_factory() as conn:
            revisions = self.state._revisions(conn, execution_id)
        if len(revisions) != revision.revision_number or revisions[-1] != revision:
            raise DynamicStateError("extended_revision_count")
        parent = None
        for index, item in enumerate(revisions, 1):
            if (item.execution_id != execution_id or item.revision_number != index
                    or item.parent_revision_sha256 != parent or item.binding != revision.binding
                    or item.normalized_sha256 != revision.normalized_sha256
                    or item.project_id != revision.project_id
                    or item.authorization_version != revision.authorization_version):
                raise DynamicStateError("extended_revision_chain")
            parent = dynamic_plan_revision_sha256(item)
        if parent != self.state.snapshot(execution_id).active_revision_sha256:
            raise DynamicStateError("extended_revision_hash")
        refs = super()._references_for_revision(execution_id, revisions[0])
        return tuple(ref for ref in refs if ref.selector.section == "dimensions"
                     and ref.selector.key == "region" and ref.expected_kind == "text")


def build_extended_worker(*, goal: RevenueGoal, store: ExtendedState, ledger: ExtendedLedger,
                          analysis, binding, executor, authorization_context,
                          mock_opener, after_complete=None):
    if (not isinstance(store, ExtendedState) or not isinstance(ledger, ExtendedLedger)
            or not isinstance(ledger.settings, ExtendedPolicy) or not callable(mock_opener)):
        raise ValueError("extended_local_dependencies_required")
    planner = ExtendedPlanner(
        goal=goal, enabled=True, state=store, ledger=ledger,
        settings=DeepSeekPlannerSettings(enabled=True, api_key="synthetic-mock-only"),
        opener=GuardedDynamicOpener(transport=mock_opener),
        catalog=analysis.planner_catalog(binding), authorization_context=authorization_context,
        after_complete=after_complete,
    )
    controller = ExtendedController(
        planner=planner, executor=executor, state=store, authorization_context=authorization_context,
        principal=DATASET_ANALYSIS_PRINCIPAL, clock_ms=lambda: int(store.clock().timestamp()*1000),
    )
    return controller, VerifiedTerminalDynamicWorker(
        controller=controller, store=store, settings=DynamicWorkerSettingsV1(enabled=True),
    )
