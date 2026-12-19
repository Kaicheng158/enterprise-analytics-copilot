"""Local Analysis Studio. Only signed, owner-scoped navigation is stored here."""

from contextlib import nullcontext
from datetime import UTC, datetime
from decimal import Decimal
import hmac
import json
from typing import Literal
from uuid import UUID

from fastapi import Cookie, Header, HTTPException
from pydantic import Field

from backend.discovery.period_review import investigate
from .brief import BriefService, require
from .brief_policy import Reject
from .brief_routes import boundary
from .models import ProductContract, ProductFacadeFailure
from .regional import check_regions
from .studio_focus import Clarify, facts, resolve


class Series(BriefService):
    def __init__(self, ds, principal, project, revision, grant):
        super().__init__(ds, principal, project, revision)
        self.grant = grant
        self.region = next((c.name for c in self.table.columns
                            if (c.role or c.name.casefold()) in {"region", "地区"}), None)
        fields = [c.name for c in self.table.columns]
        t, a = map(fields.index, (self.scope.period, self.scope.measure))
        self.cells = {}
        for row in self.table.rows:
            key = (row[t].value, row[fields.index(self.region)].value if self.region else "")
            require(key not in self.cells)
            self.cells[key] = (Decimal(row[a].value), row[a].location.row)
        if len(self.cells) > 200:
            raise HTTPException(422, "capacity")
        self.names = sorted({name for _, name in self.cells})
        self.authorize()

    def authorize(self):
        if self.region:
            require(len(self.names)*len(self.scope.months) == len(self.cells))
            check_regions(self.names, self)

    def request(self, tag):
        base = super().request(tag)
        step = base.operations[0]
        dimensions = [self.scope.period] + ([self.region] if self.region else [])
        signature = self.sign("studio-d1", step.operation_id, dimensions)[:24]
        return base.model_copy(update={"operations": (step.model_copy(update={
            "operation_id": f"std1_{tag}_{signature}",
            "arguments": dict(step.arguments, group_by=dimensions),
        }),)})

    def validate(self, task):
        return self.validate_operation(task, r"std1_([a-f0-9]{16})_[a-f0-9]{24}")

    def compute(self):
        req = self.request(self.sign("full")[:16])
        key = self.sign("series", req.operations[0].operation_id)
        task = self.agent.submit(req, idempotency_key=key).execution.execution_id
        if self.validate(task).status != "completed":
            self.run(task)
        return self.restore(str(task))

    def restore(self, task):
        view = self.read(UUID(task))
        if view["status"] != "completed":
            raise HTTPException(409, "incomplete")
        return view["report"]

    def verify(self, execution, result):
        tool, source, hashes = self.verified_aggregate(execution, result)
        s, rev = self.scope, self.revision
        dimensions = (s.period, self.region) if self.region else (s.period,)
        require(source.columns == (*dimensions, s.measure) and source.row_start == 2
                and source.row_end == len(self.cells)+1
                and tool.scanned_rows == tool.matched_rows == len(tool.rows) == len(self.cells))
        values = {}
        for row in tool.rows:
            require(tuple(d.key for d in row.dimensions) == dimensions)
            require(row.dimensions[0].result.kind == "date")
            if self.region:
                require(row.dimensions[1].result.kind == "text")
            key = (row.dimensions[0].result.value,
                   row.dimensions[1].result.value if self.region else "")
            (amount,) = row.measures
            require(key in self.cells and key not in values and amount.key == "amount"
                    and amount.result.kind == "decimal" and amount.result.unit == s.currency
                    and Decimal(amount.result.value) == self.cells[key][0])
            values[key] = str(int(self.cells[key][0] * 100))
        rows = [[values[d, n] for n in self.names] for d in s.months]
        totals = [sum(map(int, row)) for row in rows]
        require(totals == [int(v*100) for v in s.totals])
        self.authorize()
        return dict(id=str(rev.dataset_revision_id), asset=str(rev.asset_id),
                    filename=rev.original_filename, name=rev.dataset_name,
                    version=rev.revision_number, currency=s.currency,
                    regions=self.names if self.region else [],
                    months=[d[:7] for d in s.months], values=rows, totals=list(map(str, totals)),
                    lines=[[self.cells[d, n][1] for n in self.names] for d in s.months],
                    source=rev.source_sha256, normalized=rev.normalized_sha256,
                    receipts=hashes, task=str(execution.execution_id))


class Start(ProductContract):
    id: str = Field(min_length=36, max_length=36)
    revision: str = Field(min_length=36, max_length=36)
    question: str = Field(min_length=1, max_length=400)
    peer: str | None = Field(None, min_length=36, max_length=36)


class Pair(ProductContract):
    id: str = Field(pattern=r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$")
    orders: str = Field(pattern=r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$")
    settlements: str = Field(pattern=r"^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$")


class Edit(ProductContract):
    version: int = Field(ge=1)
    action: Literal["ask", "jump", "pin", "unpin", "select", "restore", "initial", "explore"]
    question: str | None = Field(None, min_length=1, max_length=400)
    peer: str | None = Field(None, min_length=36, max_length=36)
    index: int | None = Field(None, ge=0)
    m: int | None = Field(None, ge=0)
    r: int | None = Field(None, ge=-1)


def question(doc, text, sources, peer):
    if len(doc["logs"]) >= 100:
        raise HTTPException(422, "limit")
    try:
        focus = resolve(text, sources[0], doc.get("focus"))
    except Clarify as error:
        if not doc["logs"]:
            raise HTTPException(422, error.args[0]) from None
        doc["logs"].append(dict(q=text, reason=error.args[0]))
        return
    if focus["kind"] == "versions" and len(sources) < 2:
        if not peer:
            raise HTTPException(422, "peer")
        sources.append(peer())
    doc.update(cursor=len(doc["logs"]), focus=focus)
    doc["logs"].append(dict(q=text, focus=focus))


def edit(doc, body, sources, peer):
    i, logs, pins = body.index, doc["logs"], doc["pins"]
    action = body.action
    if action == "ask":
        require(body.question)
        question(doc, body.question, sources, peer)
    elif action in {"select", "explore"}:
        if action == "explore":
            doc.update(cursor=0, focus=logs[0]["focus"])
        require(body.m is not None and body.m < len(sources[0]["months"])
                and body.r is not None and body.r < len(sources[0]["regions"]))
        doc["focus"] = dict(doc["focus"], m=body.m, r=body.r)
    elif action == "jump":
        require(i is not None and i < len(logs) and "focus" in logs[i])
        doc.update(cursor=i, focus=logs[i]["focus"])
    elif action in {"pin", "initial"}:
        pin = (dict(index=0, focus=logs[0]["focus"]) if action == "initial"
               else dict(index=doc["cursor"], focus=doc["focus"]))
        if pin not in pins:
            require(len(pins) < 100)
            pins.append(pin)
    else:
        require(i is not None and i < len(pins))
        if action == "unpin":
            pins.pop(i)
        else:
            doc.update(cursor=pins[i]["index"], focus=pins[i]["focus"])


def create_studio_table(conn):
    conn.execute("""CREATE TABLE product_facade.studio_sessions(
        project uuid NOT NULL, owner_id uuid NOT NULL, id uuid PRIMARY KEY,
        version int NOT NULL, data jsonb NOT NULL, signature text NOT NULL,
        updated timestamptz NOT NULL DEFAULT clock_timestamp())""")
    conn.execute("REVOKE ALL ON product_facade.studio_sessions FROM PUBLIC")


def mount_studio(app, ds, cookie, reader, writer, grant, *, persistent=False, report_read=nullcontext):
    base = "/product-api/v2/projects/{project_id}/studio"
    session = Cookie(default=None, alias=cookie)
    header = Header(default=None, alias="X-CSRF-Token")
    if not persistent:
        with ds._connections() as conn, conn.transaction():
            create_studio_table(conn)

    from .reconciliation import Side, align, reconcile

    def pair_jobs(user, project, request):
        a = Side(ds, user, project, UUID(request.orders), "due")
        b = Side(ds, user, project, UUID(request.settlements), "paid")
        align(a, b)
        return [a, b]

    def process(user, project, uid, body=None):
        identity = project, user.user_id, uid
        key = ds._settings.idempotency_secret.get_secret_value().encode()

        def sign(doc):
            payload = json.dumps(["studio-d1", *map(str, identity), doc], sort_keys=True)
            return hmac.digest(key, payload.encode(), "sha256").hex()

        def job(rev):
            try:
                return Series(ds, user, project, UUID(rev), grant)
            except Reject as exc:
                code = "coverage" if exc.args == ("missing_month",) else "schema"
                raise HTTPException(422, code) from None

        with ds._connections() as c:
            row = c.execute("""SELECT data, signature, version FROM product_facade.studio_sessions
                            WHERE project=%s AND owner_id=%s AND id=%s""", identity).fetchone()
        creating = isinstance(body, (Start, Pair))
        if row:
            doc, mac, version = row
            require(hmac.compare_digest(sign(doc), mac) and doc["version"] == version)
            if creating:
                require(doc["start"] == body.model_dump())
                body = None
            elif body and body.version != version:
                raise HTTPException(409, "stale")
            if doc.get("kind") == "reconcile":
                require(body is None)
                jobs = pair_jobs(user, project, Pair.model_validate(doc["start"]))
                require([str(j.binding.dataset_revision_id) for j in jobs] == [r["id"] for r in doc["refs"]])
            else:
                jobs = [job(ref["id"]) for ref in doc["refs"]]
            sources = [j.restore(ref["task"]) for j, ref in zip(jobs, doc["refs"], strict=True)]
        elif isinstance(body, Pair):
            jobs = pair_jobs(user, project, body)
            sources = []
            for current in jobs:
                for side in jobs:
                    side.authorize()
                sources.append(current.compute())
            version = 0
            doc = dict(kind="reconcile", id=str(uid), start=body.model_dump(), logs=[], pins=[])
        elif creating:
            main = job(body.revision)
            try:
                initial = resolve(body.question, dict(months=[d[:7] for d in main.scope.months],
                                            regions=main.names if main.region else []))
            except Clarify as err:
                raise HTTPException(422, err.args[0]) from None
            if initial["kind"] == "versions" and not body.peer:
                raise HTTPException(422, "peer")
            version = 0
            doc = dict(id=str(uid), start=body.model_dump(), logs=[], pins=[])
            jobs, sources = [main], [main.compute()]
        else:
            raise HTTPException(404, "missing")

        def compare():
            main = jobs[0]
            other = job(body.peer)
            if (other.revision.asset_id != main.revision.asset_id or
                    other.binding == main.binding or other.scope.months != main.scope.months or
                    other.scope.currency != main.scope.currency or other.names != main.names):
                raise HTTPException(422, "alignment")
            jobs.append(other)
            return other.compute()

        if body and not isinstance(body, Pair):
            if body.peer and (len(sources)>1 or not creating and body.action!="ask"):
                raise HTTPException(422, "alignment")
            peer = compare if body.peer else None
            if creating:
                question(doc, body.question, sources, peer)
            else:
                edit(doc, body, sources, peer)
        if body:
            doc.update(version=version+1, date=datetime.now(UTC).isoformat(),
                       refs=[dict(id=s["id"], task=s["task"]) for s in sources])

        result = reconcile(jobs[0].entries, jobs[1].entries) if doc.get("kind") == "reconcile" else None
        if result is None:
            # Derive each visited scope once from the primary verified receipt, never a peer.
            scopes = {item["focus"]["r"] for item in [doc, *doc["logs"], *doc["pins"]]
                      if item.get("focus", {}).get("kind") == "trend"}
            if scopes:
                source = sources[0]
                source["reviews"] = {str(r): investigate(source, r) for r in sorted(scopes)}
        # Recheck all sources inside the same revocation fence as retirement.
        with ds._authorization.project_write_fence(user, project), ds._connections() as c, c.transaction():
            for j, s in zip(jobs, sources, strict=True):
                require(j.analysis.binding_context(j.binding) == j.ctx)
                j.analysis.require_task_read(UUID(s["task"]))
                j.authorize()
            if result is not None:
                live_pair(c, project, jobs)
            if body:
                args = doc["version"], json.dumps(doc), sign(doc)
                if version:
                    saved = c.execute("""UPDATE product_facade.studio_sessions
                        SET version=%s, data=%s, signature=%s, updated=clock_timestamp()
                        WHERE project=%s AND owner_id=%s AND id=%s AND version=%s""",
                                      (*args, *identity, version))
                else:
                    saved = c.execute("""INSERT INTO product_facade.studio_sessions
                        (project,owner_id,id,version,data,signature) VALUES (%s,%s,%s,%s,%s,%s)
                        ON CONFLICT DO NOTHING""", (*identity, *args))
                if saved.rowcount != 1:
                    raise HTTPException(409, "stale")
            if result is not None:
                live_pair(c, project, jobs)
                return dict(doc=doc, sources=sources, reconciliation=result)
            # Rebuild all amounts from current verified receipts. No stored answer text.
            for item in doc["logs"] + doc["pins"]:
                if "focus" in item:
                    item["facts"] = facts(sources, item["focus"])
            return dict(doc=doc, sources=sources, facts=facts(sources, doc["focus"]))

    @app.post("/product-api/v2/projects/{project_id}/reconciliation")
    def match(project_id: UUID, body: Pair, token: str | None = session, csrf: str | None = header):
        user = writer(token, csrf)
        with boundary():
            return process(user, project_id, UUID(body.id), body)

    def live_pair(c, project, jobs):
        rows = c.execute("""SELECT retention_until FROM dataset_store.asset_revisions
                            WHERE project_id=%s AND revision_id=ANY(%s) AND state='ready'
                            ORDER BY revision_id FOR SHARE""",
                         (project, [job.binding.asset_revision_id for job in jobs])).fetchall()
        require(len(rows) == 2)
        now = c.execute("SELECT clock_timestamp()").fetchone()[0]
        require(all(not until or until > now for (until,) in rows))

    @app.get(base)
    def history(project_id: UUID, token: str | None = session):
        user = reader(token)
        with boundary(), report_read(), ds._authorization.project_write_fence(user, project_id), ds._connections() as c:
            ids = c.execute("""SELECT id, s.data->'refs' FROM product_facade.studio_sessions s
                WHERE project=%s AND owner_id=%s AND NOT EXISTS (
                  SELECT FROM jsonb_array_elements(s.data->'refs') ref
                  WHERE NOT EXISTS (
                    SELECT FROM dataset_store.dataset_revisions d
                    JOIN dataset_store.asset_revisions a
                      ON (a.project_id,a.revision_id)=(d.project_id,d.asset_revision_id)
                    JOIN product_auth.project_task_bindings b ON b.project_id=d.project_id
                    WHERE d.project_id=s.project AND d.dataset_revision_id::text=ref->>'id'
                      AND b.execution_id::text=ref->>'task' AND b.state='active'
                      AND a.state='ready' AND (a.retention_until IS NULL OR a.retention_until>clock_timestamp())
                  )
                ) ORDER BY updated DESC""",
                            (project_id, user.user_id)).fetchall()
            # Check each distinct revision only within this request and authorization fence.
            allowed = {}
            visible = []
            for uid, refs in ids:
                for ref in refs:
                    revision = UUID(ref["id"])
                    if revision not in allowed:
                        try:
                            ds.get_revision(user, project_id, revision)
                        except ProductFacadeFailure as error:
                            if error.code != "product_resource_unavailable":
                                raise
                            allowed[revision] = False
                        else:
                            allowed[revision] = True
                    if not allowed[revision]:
                        break
                else:
                    visible.append(str(uid))
            return {"ids": visible}

    @app.get(base + "/{uid}")
    def reopen(project_id: UUID, uid: UUID, token: str | None = session):
        with boundary(), report_read():
            return process(reader(token), project_id, uid)

    @app.post(base)
    def create(project_id: UUID, body: Start, token: str | None = session, csrf: str | None = header):
        user = writer(token, csrf)
        with boundary():
            return process(user, project_id, UUID(body.id), body)

    @app.post(base + "/{uid}")
    def update(project_id: UUID, uid: UUID, body: Edit,
               token: str | None = session, csrf: str | None = header):
        user = writer(token, csrf)
        with boundary():
            return process(user, project_id, uid, body)
