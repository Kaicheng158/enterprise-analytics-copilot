"""One authenticated monthly task per queue claim. No text or provider in durable state."""

from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import hmac
import json
import logging
import re
import time
from uuid import uuid4

from psycopg import sql

from backend.authorization import project_scope_key
from backend.datasets.analysis_models import DatasetAnalysisSettings
from backend.planning.checkpoint_store import (
    PostgresCheckpointStore,
    canonical_json_sha256,
)
from backend.planning.dataset_agent_runtime import (
    DurableDatasetAgentRuntime,
    DurableDatasetPlanner,
)
from backend.planning.dataset_models import (
    DatasetAgentRequest,
    DatasetAgentSettings,
    DatasetPlan,
)
from backend.planning.dataset_provider import DeterministicDatasetPlanProvider
from backend.planning.task_queue import (
    PersistentAgentQueueSettings,
    PersistentAgentQueueWorker,
)
from backend.planning.worker_runtime import DurableWorkerRuntime, DurableWorkerSettings
from backend.tools.dataset_analysis import (
    AuthorizedDatasetAnalysisRuntime,
    build_dataset_analysis_executor,
)

from .brief_policy import intent, resolve, summary
from .models import DatasetRevisionBinding


class Unverified(Exception):
    """Do not publish a result or identify the failing object."""


def require(ok):
    if not ok:
        raise Unverified()


class TargetStore(PostgresCheckpointStore):
    """Narrow the existing atomic queue selection, including its authorization predicate."""

    target = None

    def _ensure_atomic_project_binding(self, connection, execution_id, scope_key, binding, now):
        # Serialize submission with revision invalidation, including idempotent retries.
        require(connection.execute(
            """WITH locked AS MATERIALIZED (
                   SELECT retention_until FROM dataset_store.asset_revisions
                   WHERE project_id=%s AND revision_id=%s AND state='ready' FOR SHARE
               )
               SELECT 1 FROM locked
               WHERE retention_until IS NULL OR retention_until>clock_timestamp()""",
            self.revision_scope,
        ).fetchone())
        super()._ensure_atomic_project_binding(connection, execution_id, scope_key, binding, now)

    def _task_authorization_predicate(self, execution_alias):
        predicate = super()._task_authorization_predicate(execution_alias)
        require(self.target is not None)
        return predicate + sql.SQL(" AND {}.execution_id={}").format(
            sql.Identifier(execution_alias), sql.Literal(self.target)
        )


class BriefService:
    """Request-scoped adapter. Re-resolve evidence and the signed plan on every read."""

    def __init__(self, ds, principal, project, revision):
        self.principal = principal
        self.project = project
        self.ds = ds
        r = self.revision = ds.get_revision(principal, project, revision)
        self.binding = DatasetRevisionBinding(
            asset_id=r.asset_id,
            asset_revision_id=r.asset_revision_id,
            dataset_revision_id=revision,
        )
        self.analysis = AuthorizedDatasetAnalysisRuntime(
            ds._connections,
            ds._authorization,
            ds._persistence,
            principal=principal,
            project_id=project,
            settings=DatasetAnalysisSettings(enabled=True),
        )
        self.ctx = self.analysis.binding_context(self.binding)
        dataset = ds._load(project, revision)
        require(
            dataset.normalized_sha256
            == self.ctx.normalized_sha256
            == r.normalized_sha256
        )
        self.scope = self.resolve_scope(dataset, datetime.now(UTC).date())
        self.table = dataset.tables[0]
        self.secret = ds._settings.idempotency_secret.get_secret_value().encode()
        self.store = TargetStore(
            ds._connections,
            schema="agent_runtime",
            idempotency_secret=bytes.fromhex(self.sign("store")),
            max_active_executions=20,
            project_authorization_enabled=True,
        )
        self.store.revision_scope = (project, r.asset_revision_id)
        self.provider = DeterministicDatasetPlanProvider()
        settings = DatasetAgentSettings(enabled=True)
        planner = DurableDatasetPlanner(
            self.provider,
            self.store,
            self.analysis,
            build_dataset_analysis_executor(self.analysis),
            settings=settings,
        )
        worker_settings = DurableWorkerSettings(enabled=True)
        worker = DurableWorkerRuntime(self.store, settings=worker_settings)
        self.agent = DurableDatasetAgentRuntime(planner, worker, settings=settings)
        self.queue = PersistentAgentQueueWorker(
            self.store,
            self.agent,
            scope_key=project_scope_key(project),
            settings=PersistentAgentQueueSettings(
                enabled=True, lease_ttl_seconds=worker_settings.lease_ttl_seconds
            ),
        )

    resolve_scope = staticmethod(resolve)

    def sign(self, *values):
        payload = json.dumps(
            ["monthly-sales-mom-v1", *values], sort_keys=True, separators=(",", ":")
        )
        return hmac.new(self.secret, payload.encode(), sha256).hexdigest()

    def request(self, tag):
        s = self.scope
        signature = self.sign(
            "target",
            tag,
            str(self.principal.user_id),
            self.ctx.model_dump(mode="json"),
            self.revision.source_sha256,
            s.months[-2:],
            s.measure,
            s.period,
            s.currency,
        )[:24]
        return DatasetAgentRequest(
            project_id=self.project,
            binding=self.binding,
            operations=(
                dict(
                    operation_id=f"mom1_{tag}_{signature}",
                    tool_name="aggregate_dataset_revision",
                    arguments=dict(
                        group_by=[s.period],
                        aggregations=[
                            dict(result_id="amount", function="sum", field=s.measure)
                        ],
                        limit=200,
                    ),
                ),
            ),
        )

    def submit(self, body, key):
        digest = self.ds._key_hash(key)
        mode = intent(body.question)
        tag = mode[0] + self.sign("question", body.question, mode)[:24]
        request = self.request(tag)
        if mode == "confirm":

            def token(deadline):
                mac = self.sign(
                    "confirm",
                    request.operations[0].operation_id,
                    str(self.principal.session_id),
                    digest,
                    deadline,
                )
                return f"{deadline}.{mac}"

            now = int(time.time())
            if body.confirmation is None:
                a, b = self.scope.months[-2:]
                return dict(
                    status="confirm",
                    confirmation=token(now + 300),
                    months=[a[:7], b[:7]],
                    message=f"全期未覆盖。仅比较文件中 {b[:7]} 与 {a[:7]} 全部地区销售额，无法判断其他月份是否异常。继续吗？",
                )
            deadline = int(body.confirmation.split(".")[0])
            require(
                now < deadline <= now + 300
                and hmac.compare_digest(body.confirmation, token(deadline))
            )
        else:
            require(body.confirmation is None)
        require(self.analysis.binding_context(self.binding) == self.ctx)
        created = self.agent.submit(request, idempotency_key="mom1_" + digest)
        task = created.execution.execution_id
        self.validate(task)
        return dict(status="accepted", task_id=str(task))

    def validate(self, task):
        return self.validate_operation(task, r"mom1_([cd][a-f0-9]{24})_[a-f0-9]{24}")

    def validate_operation(self, task, pattern):
        self.analysis.require_task_read(task)
        execution = self.store.get_execution(task)
        plan = execution.plan
        require(isinstance(plan, DatasetPlan) and plan.binding == self.binding)
        match = re.fullmatch(
            pattern,
            plan.steps[0].request_operation_id or "",
        )
        require(match)
        expected = DatasetPlan.model_validate_json(
            self.provider.propose(self.request(match[1]), self.ctx), strict=True
        )
        require(
            expected == plan and execution.request_sha256 == expected.request_sha256
        )
        return execution

    def run(self, task):
        try:
            self.validate(task)
            self.store.target = task
            outcome = self.queue.run_once(worker_id="brief-" + uuid4().hex)
            if outcome.outcome == "worker_error":
                logging.getLogger(__name__).warning("brief_worker_error")
        except Exception as error:
            # Leave recoverable work to the existing lease and reconciliation policy.
            logging.getLogger(__name__).warning(
                "brief_dispatch_stopped %s", type(error).__name__
            )

    def read(self, task):
        execution = self.validate(task)
        view = self.agent.get(task)
        response = dict(status=view.status, task_id=str(task))
        if view.status == "completed":
            execution = self.validate(task)
            require(execution.status == "completed")
            response["report"] = self.verify(execution, view.result)
        require(self.analysis.binding_context(self.binding) == self.ctx)
        self.analysis.require_task_read(task)
        return response

    def check_receipt(self, execution, step, receipt):
        if step.kind == "tool":
            action, args = step.tool_call.name, step.tool_call.arguments
        else:
            action = step.computation.operation
            args = step.computation.model_dump(mode="json")
        require(
            receipt.action_name == action
            and receipt.idempotency_token == self.store.derive_step_token(
                execution.execution_id, execution.plan_sha256, step.step_id
            )
            and receipt.input_sha256 == canonical_json_sha256(args)
        )
        if receipt.status == "succeeded":
            require(receipt.output_sha256 == canonical_json_sha256(receipt.output))

    def verified_aggregate(self, execution, result):
        task, plan = execution.execution_id, execution.plan
        self.store.audit_execution_consistency(task)
        receipts = {r.step_id: r for r in self.store.list_receipts(task)}
        require(len(receipts) == 2)
        (tool,) = result.results
        require(
            result.status == tool.status == "completed"
            and tool.operation == "aggregate"
            and not tool.findings
            and not result.clarifications
            and result.plan_id == plan.plan_id
            and result.normalized_sha256 == self.ctx.normalized_sha256
            and result.binding == self.binding
            and result.sources == tool.sources
        )
        hashes = []
        for step, output in zip(plan.steps, (tool, result), strict=True):
            r = receipts[step.step_id]
            self.check_receipt(execution, step, r)
            if step.kind == "tool":
                require(tool.parameters_sha256 == r.input_sha256)
            require(
                r.status == "succeeded"
                and r.output_sha256 == canonical_json_sha256(output.model_dump(mode="json"))
            )
            hashes.append(r.output_sha256)

        (source,) = tool.sources

        require(
            tool.project_id == source.project_id == result.project_id == self.project
            and source.normalized_sha256 == self.ctx.normalized_sha256
            and source.table_index == 1
            and source.sheet == self.table.sheet
        )
        for field, value in self.binding.model_dump().items():
            require(getattr(tool, field) == getattr(source, field) == value)
        return tool, source, hashes

    def verify(self, execution, result):
        tool, source, hashes = self.verified_aggregate(execution, result)
        s = self.scope
        count = len(self.table.rows)
        require(
            source.columns == (s.period, s.measure)
            and source.row_start == 2
            and source.row_end == count + 1
            and tool.scanned_rows == tool.matched_rows == count
        )
        totals = {}
        for row in tool.rows:
            (period,) = row.dimensions
            (amount,) = row.measures
            require(
                period.key == s.period
                and period.result.kind == "date"
                and amount.key == "amount"
                and amount.result.kind == "decimal"
                and amount.result.unit == s.currency
                and period.result.value not in totals
            )
            totals[period.result.value] = Decimal(amount.result.value)
        require(totals == dict(zip(s.months, s.totals, strict=True)))
        r = self.revision
        return dict(
            **summary(s),
            filename=r.original_filename,
            sheet=source.sheet,
            revision=r.revision_number,
            revision_id=str(r.dataset_revision_id),
            normalized=r.normalized_sha256,
            receipts=hashes,
            confirmed=execution.plan.steps[0].request_operation_id.startswith("mom1_c"),
        )

    def latest(self):
        return self.latest_operation("mom1_")

    def latest_operation(self, prefix):
        with self.ds._connections() as connection:
            row = connection.execute(
                """
                SELECT e.execution_id FROM agent_runtime.executions e
                JOIN product_auth.project_task_bindings b ON e.execution_id=b.execution_id
                WHERE e.scope_key=%s AND b.project_id=%s AND b.owner_user_id=%s
                  AND b.state='active' AND b.authorization_version=%s
                  AND e.plan_json->'binding'->>'dataset_revision_id'=%s
                  AND left(e.plan_json->'steps'->0->>'request_operation_id',%s)=%s
                ORDER BY e.created_at DESC, e.execution_id DESC LIMIT 1
                """,
                (
                    project_scope_key(self.project),
                    self.project,
                    self.principal.user_id,
                    self.ctx.authorization_version,
                    str(self.binding.dataset_revision_id),
                    len(prefix), prefix,
                ),
            ).fetchone()
        if row:
            self.validate(row[0])
        return dict(task_id=str(row[0]) if row else None)

    def history(self, before=None):
        return self._history("mom1_", before)

    def _history(self, prefix, before, parent=None):
        # Resolve the cursor inside the same authorized set. A task outside this
        # revision or parent must not act as an ordering oracle.
        if before:
            require(self.validate(before).status == "completed")
        with self.ds._connections() as connection:
            rows = connection.execute(
                """
                WITH eligible AS (
                    SELECT e.execution_id, e.created_at
                    FROM agent_runtime.executions e
                    JOIN product_auth.project_task_bindings b USING (execution_id)
                    WHERE e.scope_key=%s AND b.project_id=%s AND b.owner_user_id=%s
                      AND b.state='active' AND b.authorization_version=%s
                      AND e.status='completed'
                      AND e.plan_json->'binding'->>'dataset_revision_id'=%s
                      AND left(e.plan_json->'steps'->0->>'request_operation_id',%s)=%s
                )
                SELECT execution_id, created_at FROM eligible
                WHERE %s::uuid IS NULL OR (created_at, execution_id) <
                    (SELECT created_at, execution_id FROM eligible WHERE execution_id=%s)
                ORDER BY created_at DESC, execution_id DESC LIMIT 4
                """,
                (
                    project_scope_key(self.project), self.project, self.principal.user_id,
                    self.ctx.authorization_version, str(self.binding.dataset_revision_id),
                    len(prefix), prefix, before, before,
                ),
            ).fetchall()
        items = []
        for task, timestamp in rows[:3]:
            require(self.read(task)["status"] == "completed")
            items.append(dict(task_id=str(task), created_at=timestamp.isoformat()))
        require(self.analysis.binding_context(self.binding) == self.ctx)
        for task, _ in rows[:3]:
            self.analysis.require_task_read(task)
        return dict(
            project_id=str(self.project), revision_id=str(self.binding.dataset_revision_id),
            parent_id=str(parent) if parent else None, items=items,
            next_before=items[-1]["task_id"] if len(rows) > 3 else None,
        )
