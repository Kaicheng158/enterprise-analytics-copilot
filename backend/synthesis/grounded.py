"""Local-only regional revenue synthesis. No credentials or network fallback."""
from decimal import Decimal
from hashlib import sha256
import json
from threading import Lock
from urllib.request import Request
from typing import Literal

from backend.datasets.analysis_models import DatasetSourceSpan
from backend.planning.checkpoint_store import canonical_json_sha256 as digest
from backend.planning.dynamic_completion_verification import verified_terminal
from backend.product_facade.models import (AnalysisSourceReference, AnalysisReportV1, ChartSeries, ChartSpecV1,
                                          ProductContract, ReportSection)
from .models import ReceiptReferenceV1
from .service import _source, _unique_sources


class Evidence(ProductContract):
    metric: Literal["rank", "sum", "average"]
    receipt: ReceiptReferenceV1
    source_indexes: tuple[int, ...]


class Answer(ProductContract):
    text: str
    sources: tuple[AnalysisSourceReference, ...]
    limitation: str
    evidence: tuple[Evidence, ...]
    chart: ChartSpecV1 | None
    report: AnalysisReportV1 | None


def require(ok):
    if not ok:
        raise ValueError("grounded_validation_failed")


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def propose(opener, token, metrics):
    public = dict(version="grounded-v1", token=token, order=metrics)
    body = dict(model="deepseek-flash", response_format={"type": "json_object"},
                messages=[dict(role="system", content="Return only the supplied JSON object. "
                               "You may reorder the metrics for presentation."),
                          dict(role="user", content=json.dumps(public))])
    request = Request("https://mock.invalid/chat/completions", data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json"})
    with opener(request, timeout=5) as response:
        raw = response.read(8193)
    require(len(raw) <= 8192)
    payload = json.loads(raw, object_pairs_hook=unique)
    choice, = payload["choices"]
    msg = choice["message"]
    require(payload["model"] == body["model"] and choice["finish_reason"] == "stop"
            and set(msg) == {"role", "content"} and msg["role"] == "assistant")
    draft = json.loads(msg["content"], object_pairs_hook=unique)
    order = draft["order"]
    require(isinstance(order, list) and sorted(order) == sorted(metrics)
            and draft == dict(public, order=order))
    return order


def collect(store, eid, goal, authorize, catalog):
    snapshot, count = verified_terminal(store, store.snapshot(eid), authorize)
    require(snapshot.status == "completed" and count == 2 + goal.include_average)
    with store.connection_factory() as conn:
        plans = store._revisions(conn, eid)
    receipts = store.list_receipts(eid)
    require(len(plans) == len(receipts) == count)
    values, links, sources = {}, {}, ()
    parent = None
    for i, (plan, receipt) in enumerate(zip(plans, receipts)):
        p = plan.model_dump(mode="json")
        step, = p["steps"]
        args = step["arguments"]
        out = receipt.output
        require(p["parent_revision_sha256"] == parent and p["revision_number"] == i+1
                and plan.execution_id == receipt.execution_id == eid
                and snapshot.request_sha256 == digest(dict(question_sha256=sha256(goal.question.encode()).hexdigest(),
                    catalog_sha256=digest(catalog.model_dump(mode="json")),
                    **{k:p[k] for k in ("project_id","binding","normalized_sha256","authorization_version")}))
                and args["binding"] == p["binding"] and out["project_id"] == p["project_id"]
                and all(out[k] == v for k,v in p["binding"].items())
                and receipt.step_id == step["step_id"] == snapshot.completed_step_ids[i]
                and receipt.action_name == step["tool_name"] and receipt.status == "succeeded"
                and digest(out) == receipt.output_sha256 and args["table_index"] == args["limit"] == 1)
        parent = digest(p)
        row, = out["rows"]
        cell, = row["measures"]
        value = cell["result"]
        require(value["kind"] == "decimal" and value["unit"] == "USD"
                and Decimal(value["value"]).is_finite())
        if not i:
            dim, = row["dimensions"]
            region = dim["result"]["value"]
            require(step["tool_name"] == "rank_dataset_revision" and dim["key"] == "region"
                    and region in ("North","South","East","West") and args["dimension"] == "region"
                    and args["measure"] == "revenue" and args.get("aggregation","sum") == "sum"
                    and args.get("direction","highest") == goal.direction and not args.get("filters"))
            metric = "rank"
        else:
            link, = step["result_bindings"]
            ref = link["reference"]
            spec, = args["aggregations"]
            metric = spec["function"]
            require(step["tool_name"] == "aggregate_dataset_revision" and not args["group_by"]
                    and spec["field"] == "revenue" and cell["key"] == spec["result_id"]
                    and metric in ("sum","average") and metric not in values
                    and ref["producer_step_id"] == receipts[0].step_id
                    and ref["receipt_output_sha256"] == receipts[0].output_sha256
                    and ref["execution_id"] == str(eid) and ref["binding"] == p["binding"]
                    and ref["selector"]["section"] == "dimensions" and ref["selector"]["key"] == "region"
                    and ref["selector"]["row_index"] == 0
                    and args["filters"] == [dict(field="region",operator="eq",values=["__typed_result_reference__"])])
            args["filters"][0]["values"] = [region]
        require(digest(args) == receipt.input_sha256)
        spans = tuple(DatasetSourceSpan.model_validate_json(json.dumps(s)) for s in out["sources"])
        require(spans and all(s.normalized_sha256 == plan.normalized_sha256
                and s.project_id == plan.project_id and s.dataset_revision_id == plan.binding.dataset_revision_id
                and s.asset_id == plan.binding.asset_id and s.asset_revision_id == plan.binding.asset_revision_id and s.table_index == 1 for s in spans))
        spans = tuple(map(_source, spans))
        sources = _unique_sources(sources + spans)
        links[metric] = Evidence(metric=metric, source_indexes=tuple(sources.index(s) for s in spans),
            receipt=ReceiptReferenceV1(**{k:getattr(receipt,k) for k in
                ("step_id","action_name","input_sha256","output_sha256")}))
        values[metric] = value["value"]
    require(parent == snapshot.active_revision_sha256 and receipts[-1].output == snapshot.final_output
            and Decimal(values["rank"]) == Decimal(values["sum"]))
    return region, values, links, sources, digest(snapshot.model_dump(mode="json"))


def render(data, goal, mode, order):
    region, values, links, sources, _ = data
    zh = mode == "report"
    labels = {"sum":"总营收", "average":"每行平均营收"} if zh else {"sum":"Total revenue","average":"Mean revenue per row"}
    direction = {"highest":"最高","lowest":"最低"}[goal.direction] if zh else goal.direction
    title = f"{region} 的总营收{direction}" if zh else f"{region} has the {direction} total revenue"
    limit = "仅描述当前数据，无法推断原因。" if zh else "Current dataset only. No causal inference."
    lines = [f"{labels[m]} {values[m]} USD" for m in order]
    text = title + " · " + " · ".join(lines)
    chart = report = None
    if mode == "chart":
        chart = ChartSpecV1(chart_type="bar", title=title, category_labels=(region,), sources=sources,
            series=tuple(ChartSeries(label=labels[m]+" (USD)", values=(values[m],),
                         calculation_ids=(links[m].receipt.step_id,)) for m in order))
    if zh:
        sections = tuple(ReportSection(heading=labels[m], body=line, source_indexes=links[m].source_indexes)
                         for m,line in zip(order,lines))
        report = AnalysisReportV1(title=title, summary=text, sources=sources,
                                  sections=sections+(ReportSection(heading="局限",body=limit),))
    return Answer(text=text, sources=sources, limitation=limit, evidence=tuple(links[m] for m in ["rank"]+order),
                  chart=chart, report=report)


class LocalGroundedSession:
    """One attempt per local session, including unknown outcomes. Never a live runner."""
    def __init__(self, store, eid, goal, authorize, mock_opener, mode, catalog):
        require(mode in ("short","chart","report"))
        self._load = lambda: collect(store, eid, goal, authorize, catalog)
        self._goal, self._mode, self._opener = goal, mode, mock_opener
        self._attempt = Lock()
        self._published = None

    def publish(self):
        data = self._load()
        require(self._attempt.acquire(blocking=False))
        token = digest([data[-1],self._mode,[v.model_dump(mode="json") for v in data[2].values()]])
        order = propose(self._opener, token, list(data[1])[1:])
        require(self._load() == data)
        self._published = data, tuple(order)
        return self.read()

    def read(self):
        require(self._published is not None)
        data, order = self._published
        require(self._load() == data)
        return render(data, self._goal, self._mode, list(order))
