"""Signed, full-population decomposition of a verified monthly brief."""

from decimal import Decimal
import re
from unicodedata import normalize

from backend.planning.dataset_models import DatasetAgentRequest

from .brief import BriefService, require


def supported(question):
    english = " ".join(normalize("NFKC", question).casefold().split()).rstrip("?.!")
    if english.isascii():
        metric = r"(?:sales(?: revenue)?|revenue)"
        impact = rf"(?:dragged down {metric}|held back {metric}|contributed (?:the )?most to the (?:drop|decline) in {metric})"
        decline = rf"(?:had|saw) the (?:largest|biggest|steepest) (?:{metric} )?(?:drop|decline)(?: in {metric})?"
        breakdown = rf"(?:show|break down|explain) (?:the )?(?:change in {metric}|{metric} change) by region"
        return bool(re.fullmatch(
            rf"(?:please )?(?:(?:which|what) regions? (?:{impact}|{decline})|{breakdown})", english
        ))
    text = re.sub(r"\s+", "", normalize("NFKC", question).casefold())
    # Accept dimensions and arithmetic only. Unconsumed filters/time/claims stop here.
    dimension = r"地区|区域|哪个区域?|哪些区域?|各区域?|分区"
    operation = r"拖累|拉低|拖了?后腿|负贡献|拆解|拆分|分解|贡献|变化|差额"
    if not re.search(dimension, text) or not re.search(operation, text):
        return False
    if re.search("最大|最多", text) and not re.search("拖累|拉低|后腿|负贡献", text):
        return False
    rest = re.sub(
        rf"{dimension}|{operation}|销售收入|销售额?|营收|环比|最大|最多|分别|"
        r"请问|请|帮我|看看|一下|哪些|哪个|哪一|哪|各|按|对|多少|是|有|的|了|吗|呢|[?,。!]",
        "", text,
    )
    return not rest


def reconcile(report, amounts, lines):
    """Compare both marginals and every change, with no float or percent allocation."""
    months = report["months"]
    names = sorted({name for _, name in amounts})
    require(names and len(months) == 2 and len(amounts) == 2 * len(names))
    require(set(amounts) == set(lines))
    rows = []
    totals = [Decimal(0), Decimal(0)]
    for name in names:
        keys = [(m, name) for m in months]
        require(all(k in amounts for k in keys))
        a, b = (amounts[k] for k in keys)
        totals[0] += a
        totals[1] += b
        rows.append([name, f"{a:.2f}", f"{b:.2f}", f"{b-a:.2f}", *(lines[k] for k in keys)])
    require(totals == list(map(Decimal, report["amounts"])))
    rows.sort(key=lambda row: (Decimal(row[3]), row[0]))
    changes = [Decimal(row[3]) for row in rows]
    require(sum(changes) == totals[1] - totals[0] == Decimal(report["delta"]))
    leaders = [r[0] for r in rows if r[3] == rows[0][3] and changes[0] < 0]
    equation = rows[0][3] + "".join(
        (" − " if v < 0 else " + ") + f"{abs(v):.2f}" for v in changes[1:]
    )
    return dict(rows=rows, leaders=leaders, equation=f'{report["delta"]} = {equation}')


def check_regions(names, service):
    require(len({normalize("NFKC", n).casefold() for n in names}) == len(names))
    for name in names:
        require(re.fullmatch(r"[\w][\w .-]{0,63}", name) and name == name.strip())
    if service.grant is not None:
        for name in names:
            require(service.grant(service.principal, service.ctx, name) is True)


class RegionalBrief(BriefService):
    def __init__(self, ds, principal, project, revision, parent, grant=None):
        super().__init__(ds, principal, project, revision)
        self.monthly = BriefService(ds, principal, project, revision)
        self.parent = parent
        self.grant = grant
        self.prefix = "reg1_" + self.sign("parent", str(parent))[:20] + "_"
        self.region = next((c.name for c in self.table.columns
                            if (c.role or c.name.casefold()) in {"region", "地区"}), None)
        self.cells = {}
        if self.region:
            fields = [c.name for c in self.table.columns]
            t, r, m = map(fields.index, (self.scope.period, self.region, self.scope.measure))
            for row in self.table.rows:
                if row[t].value in self.scope.months[-2:]:
                    key = (row[t].value[:7], row[r].value)
                    require(key not in self.cells)
                    self.cells[key] = (Decimal(row[m].value), row[m].location.row)

    def parent_report(self):
        require(self.monthly.ctx == self.ctx)
        view = self.monthly.read(self.parent)
        require(view["status"] == "completed")
        report = view["report"]
        require(report["normalized"] == self.ctx.normalized_sha256)
        return report

    def authorize(self):
        require(self.region and 0 < len(self.cells) <= 200)
        names = {name for _, name in self.cells}
        require(len(names) * 2 == len(self.cells))
        check_regions(names, self)

    def request(self, tag):
        report = self.parent_report()
        self.authorize()
        s = self.scope
        mac = self.sign("regional-v1", str(self.parent), report, tag,
                        str(self.principal.user_id), self.ctx.model_dump(mode="json"),
                        self.revision.source_sha256, self.region)[:24]
        return DatasetAgentRequest(
            project_id=self.project, binding=self.binding,
            operations=(dict(
                operation_id=f"{self.prefix}{tag}_{mac}",
                tool_name="aggregate_dataset_revision",
                arguments=dict(
                    filters=[dict(field=s.period, operator="in", values=list(s.months[-2:]))],
                    group_by=[s.period, self.region],
                    aggregations=[dict(result_id="amount", function="sum", field=s.measure)],
                    limit=200,
                ),
            ),),
        )

    def submit(self, body, key):
        if not self.region or not supported(body.question) or len(self.cells) > 200:
            self.parent_report()
            reason = "仅支持本月报的全部地区销售额差额，不能推断原因。"
            if not self.region:
                reason = "此修订没有地区列，无法拆分。请上传带地区的月度汇总。"
            elif len(self.cells) > 200:
                reason = "地区超过 100 个，无法完整核对，未执行。"
            return dict(status="unsupported", message=reason,
                        reason="no_region" if not self.region else
                        "too_many" if len(self.cells) > 200 else "scope")
        request = self.request(self.sign("regional-question", body.question)[:12])
        created = self.agent.submit(request, idempotency_key="reg1_" + self.ds._key_hash(key))
        task = created.execution.execution_id
        self.validate(task)
        return dict(status="accepted", task_id=str(task))

    def validate(self, task):
        execution = self.validate_operation(task, self.prefix + r"([a-f0-9]{12})_[a-f0-9]{24}")
        # Validate partial receipts before a resume as well as terminal references.
        steps = {step.step_id: step for step in execution.plan.steps}
        receipts = self.store.list_receipts(task)
        for receipt in receipts:
            step = steps[receipt.step_id]
            self.check_receipt(execution, step, receipt)
        if execution.status == "completed":
            self.store.audit_execution_consistency(task)
        return execution

    def history(self, before=None):
        self.parent_report()
        self.authorize()
        page = self._history(self.prefix, before, self.parent)
        self.parent_report()
        self.authorize()
        return page

    def latest(self):
        self.parent_report()
        return self.latest_operation(self.prefix)

    def verify(self, execution, result):
        tool, source, hashes = self.verified_aggregate(execution, result)
        s = self.scope
        lines = {key: line for key, (_, line) in self.cells.items()}
        require(source.columns == (s.period, self.region, s.measure)
                and source.row_start == min(lines.values())
                and source.row_end == max(lines.values())
                and tool.scanned_rows == len(self.table.rows)
                and tool.matched_rows == len(self.cells))
        amounts = {}
        for row in tool.rows:
            period, region = row.dimensions
            (amount,) = row.measures
            require(period.key == s.period and period.result.kind == "date"
                    and period.result.value in s.months[-2:]
                    and region.key == self.region and region.result.kind == "text"
                    and amount.key == "amount" and amount.result.kind == "decimal"
                    and amount.result.unit == s.currency)
            key = (period.result.value[:7], region.result.value)
            require(key in self.cells and key not in amounts)
            amounts[key] = Decimal(amount.result.value)
            require(amounts[key] == self.cells[key][0])
        parent = self.parent_report()
        result = reconcile(parent, amounts, lines)
        self.authorize()
        return dict(**result, parent_id=str(self.parent), parent_receipts=parent["receipts"],
                    receipts=hashes, region_field=self.region,
                    **{k: parent[k] for k in ("months", "amounts", "currency", "delta",
                                              "revision_id", "normalized", "measure")})
