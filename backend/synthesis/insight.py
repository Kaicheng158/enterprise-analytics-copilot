"""Synthetic-only cross-execution insight compiler and mock transport."""
from decimal import Decimal, localcontext
import json
import re
from urllib.request import Request

from psycopg.types.json import Jsonb

from backend.planning.extended_frontier import RevenueGoal
from backend.product_facade.models import AnalysisReportV1, ReportSection, ChartSeries, ChartSpecV1
from .grounded import collect, digest, require, unique
from .service import _unique_sources

TASKS = {"brief": "short", "compare": "chart", "diagnose": "report"}
PROMPT = """Regional analyst v1. Return JSON only with token, format, gap, relation,
citations and lead. brief needs short, compare chart, diagnose report.
gap is high total minus low total in USD as canonical decimal string (strip
fractional trailing zeros). relation compares high region's row mean to low
region's row mean: higher, equal or lower. citations must be the fact IDs in
input order. lead is gap or contrast; use contrast only when relation is lower.
No causal inference, prose, customer metrics or extra fields."""
CAP = 27000  # synthetic ledger only, micro-USD
RESERVE = 3000


def number(value):
    require(re.fullmatch(r"-?(?:0|[1-9][0-9]{0,17})(?:[.][0-9]{1,12})?", value))
    return Decimal(value)


def facts(pair):
    high, low = pair
    require(high[0] != low[0])
    sources = _unique_sources(high[3] + low[3])
    require(len({(s.project_id, s.dataset_revision_id, s.asset_revision_id,
                  s.normalized_sha256, s.table_index) for s in sources}) == 1)
    records = []
    for label, data in zip(("high", "low"), pair):
        region, values, links, spans, _ = data
        for metric in ("rank", "sum", "average"):
            link = links[metric]
            number(values[metric])
            records.append(dict(id=label+"."+metric, region=region, value=values[metric],
                                unit="USD", receipt=link.receipt.model_dump(mode="json"),
                                sources=[sources.index(spans[i]) for i in link.source_indexes]))
    return records, sources


def contract(records, task, token):
    _, total, mean, _, bottom, other = [number(r["value"]) for r in records]
    require(total > bottom)  # ties have no unique winner
    with localcontext() as ctx:
        ctx.prec = 40
        gap = format((total-bottom).normalize(), "f")
    relation = "higher" if mean > other else "lower" if mean < other else "equal"
    return dict(token=token, format=TASKS[task], gap=gap, relation=relation,
                citations=[r["id"] for r in records], lead="gap")


def validate(draft, expected):
    require(type(draft) is dict)
    if draft.get("lead") == "contrast":
        require(expected["relation"] == "lower")
        expected = dict(expected, lead="contrast")
    require(draft == expected)


def request_body(records, task, token):
    public = dict(task=task, token=token, facts=[
        {k:r[k] for k in ("id","region","value","unit")} for r in records])
    body = dict(model="deepseek-flash", temperature=0, max_tokens=800, stream=False,
                thinking={"type":"disabled"}, response_format={"type":"json_object"},
                messages=[dict(role="system",content=PROMPT),
                          dict(role="user",content=json.dumps(public))])
    raw = json.dumps(body,sort_keys=True).encode()
    require(len(raw) <= 3000)
    return raw


def decode(raw, expected):
    require(0 < len(raw) <= 16384)
    data = json.loads(raw, object_pairs_hook=unique)
    choice, = data["choices"]
    msg = choice["message"]
    require(data["model"] == "deepseek-flash" and choice["finish_reason"] == "stop"
            and set(msg) == {"role","content"} and msg["role"] == "assistant")
    usage = data["usage"]
    a,b = usage["prompt_tokens"],usage["completion_tokens"]
    require(type(a) is type(b) is int and 0 < a <= 6000 and 0 < b <= 800
            and usage["total_tokens"] == a+b)
    draft = json.loads(msg["content"],object_pairs_hook=unique)
    validate(draft,expected)
    return dict(draft=draft, input=a, output=b)


class MockJournal:
    """Single database cap. Commit unknown before dispatch. No automatic resend."""
    def __init__(self, connections):
        self.connections = connections

    def reserve(self, key, fingerprint):
        with self.connections() as conn, conn.transaction():
            conn.execute("LOCK TABLE insight_mock_calls IN SHARE ROW EXCLUSIVE MODE")
            row = conn.execute("SELECT fingerprint,state,response,checksum FROM insight_mock_calls "
                               "WHERE call_key=%s", (key,)).fetchone()
            if row:
                require(row[0] == fingerprint)
                if row[1] != "ready":
                    raise RuntimeError("manual_review_required")
                require(row[3] == digest([key,fingerprint,row[2]]))
                return row[2]
            used, = conn.execute("SELECT coalesce(sum(reserved),0) FROM insight_mock_calls").fetchone()
            if used + RESERVE > CAP:
                raise RuntimeError("mock_budget_exhausted")
            conn.execute("INSERT INTO insight_mock_calls(call_key,fingerprint,state,reserved) "
                         "VALUES(%s,%s,'unknown',%s)", (key,fingerprint,RESERVE))

    def finish(self,key,fingerprint,result):
        with self.connections() as conn, conn.transaction():
            changed = conn.execute(
                "UPDATE insight_mock_calls SET state=%s,response=%s,checksum=%s "
                "WHERE call_key=%s AND fingerprint=%s AND state='unknown'",
                ("ready" if result else "rejected", Jsonb(result) if result else None,
                 digest([key,fingerprint,result]) if result else None,key,fingerprint))
            require(changed.rowcount == 1)


def present(pair, records, sources, draft, ids):
    high, low = pair
    a,b = high[0],low[0]
    top, bottom = high[1],low[1]
    gap,rel = draft["gap"],draft["relation"]
    mode = draft["format"]
    chart = report = None
    note = "仅比较当前版本的两个极值地区，行均值不代表客单价，无法据此判断原因。"
    total = f"{a} 总营收 {top['sum']} USD，{b} 为 {bottom['sum']} USD，相差 {gap} USD。"
    word = {"higher":"高于","lower":"低于","equal":"等于"}[rel]
    mean = f"{a} 每行平均营收 {top['average']} USD，{word} {b} 的 {bottom['average']} USD。"
    insight = {"lower":"总额和行均值排序相反，按行均值评估会改变两地的排名。",
               "higher":"两项指标的排名一致。","equal":"两地行均值相同，总额有差距。"}[rel]
    if mode == "chart":
        total = f"{a} exceeds {b} by {gap} USD in total revenue."
        mean = f"Mean revenue per row in {a} is {rel} " + ("to " if rel=="equal" else "than ") + f"in {b}."
        insight = {"lower":"The rankings reverse.", "higher":"Both rankings agree.",
                   "equal":"Row means tie."}[rel]
        note = "Two extremes only. Row means are not order values. No causal inference."
        chart = ChartSpecV1(chart_type="table",title=total,category_labels=(a,b),sources=sources,
            series=tuple(ChartSeries(label=label,values=(top[m],bottom[m]),
                calculation_ids=("high."+m,"low."+m)) for m,label in
                (("sum","Total USD"),("average","Mean per row USD"))))
    parts = [total,mean,insight]
    if draft["lead"] == "contrast":
        parts = [insight,total,mean]
    text = " ".join(parts)
    if mode == "report":
        report = AnalysisReportV1(title="区域营收差距",summary=text,sources=sources,
            sections=(ReportSection(heading="指标解读",body=text,source_indexes=tuple(range(len(sources)))),
                      ReportSection(heading="下一步",body="建议核对两地有效行数与记录粒度，再决定采用哪项指标。"),
                      ReportSection(heading="限制",body=note)))
    return dict(text=text, limitation=note, evidence=records, executions=list(map(str,ids)),
                sources=[s.model_dump(mode="json") for s in sources],
                report=report.model_dump(mode="json") if report else None,
                chart=chart.model_dump(mode="json") if chart else None)


class RegionalInsight:
    def __init__(self, store, authorize, catalog, high, low):
        self.ids = high,low
        self.store, self.authorize, self.catalog = store,authorize,catalog
        self.journal = MockJournal(store.connection_factory)

    def load(self):
        return tuple(collect(self.store,eid,RevenueGoal(direction=direction),
                             self.authorize,self.catalog)
                     for eid,direction in zip(self.ids,("highest","lowest")))

    def answer(self, task, *, mock_opener=None):
        require(task in TASKS)
        pair = self.load()
        records,sources = facts(pair)
        key = digest([*map(str,self.ids),task])
        token = digest([key,records,[p[-1] for p in pair]])
        expected = contract(records,task,token)
        draft = expected
        if mock_opener is not None:
            body = request_body(records,task,token)
            fingerprint = digest([body.decode(),RESERVE])
            result = self.journal.reserve(key,fingerprint)
            if result is None:
                require(pair == self.load())
                request = Request("https://mock.invalid/chat/completions",data=body,
                                  headers={"Content-Type":"application/json"})
                with mock_opener(request,timeout=10) as response:
                    raw = response.read(16385)
                try:
                    result = decode(raw,expected)
                except (ValueError,KeyError,TypeError,IndexError):
                    self.journal.finish(key,fingerprint,None)
                    raise ValueError("invalid_insight") from None
                self.journal.finish(key,fingerprint,result)
            draft = result["draft"]
            validate(draft,expected)
        answer = present(pair,records,sources,draft,self.ids)
        require(pair == self.load())
        return answer
