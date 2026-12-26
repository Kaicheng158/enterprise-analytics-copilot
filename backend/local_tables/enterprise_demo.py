"""Synthetic rehearsal on disposable Studio only. An authenticated owner can run
a role simulation. Never accept a client-selected signer, source or expression.
"""

import hmac
from fastapi import HTTPException
import psycopg

from . import operating as model, weekly_store
from .enterprise_policy import Grant, Scope, Policy, Denied

FIELDS = {"read": set(), "compare": {"version", "rules"},
          "publish": {"version", "rules", "receipt"}, "clear": {"version"},
          "revoke": {"version"}}
SOURCE = model.digest(["operating-v1", model.START, model.END, model.EXAMPLE])


def simulate(secret, now, binding, version, data, op, params, *, epoch=""):
    if op not in FIELDS or set(params) != FIELDS[op]:
        raise HTTPException(422, "enterprise_options")
    if op != "read" and params["version"] != version:
        raise HTTPException(409, "enterprise_changed")
    scope = Scope(binding, "demo", "operating")
    actors = [Grant("demo-" + role, scope, role) for role in ("analyst", "finance", "owner")]
    analyst, finance, owner = actors
    doc = data or dict(records=[], events=[], head="0"*64)
    gate = Policy(actors, secret, now, audit_head=doc["head"])
    if not gate.verify_audit(doc["events"], head=doc["head"]):
        raise Denied()
    gate.require(owner, scope, "report")
    if op == "clear":
        gate.require(owner, scope, "revoke")
        return None, None
    records = doc["records"]
    selected = records[-1] if records and records[-1]["record"]["state"] == "approved" else None
    current = model.DEFAULT
    if selected:
        current = gate.use(owner, scope, selected["record"], source=SOURCE, as_of=model.END)
        if model.run(model.EXAMPLE, current) != selected["report"]:
            raise Denied()
    if op == "revoke":
        if not selected:
            raise HTTPException(409, "enterprise_changed")
        selected["record"] = gate.revoke(owner, scope, selected["record"])
        current = model.DEFAULT
        selected = None
    previous = model.run(model.EXAMPLE, current)
    proposed = current
    receipt = None
    if op in ("compare", "publish"):
        try:
            proposed = model.rules(params["rules"])
        except ValueError:
            raise HTTPException(422, "enterprise_options") from None
        if len(records) >= 12 and op == "publish":
            raise HTTPException(409, "enterprise_full")
    report = model.run(model.EXAMPLE, proposed)
    changes = model.differences(previous, report)
    if op in ("compare", "publish"):
        issued = now
        if op == "publish":
            token = params["receipt"]
            if not isinstance(token, str) or not token.isascii() or not token[:12].isdigit():
                raise HTTPException(409, "enterprise_changed")
            issued = int(token[:12])
            if not 0 <= now - issued < 600:
                raise HTTPException(409, "enterprise_changed")
        tag = model.digest(["review-v2", binding, epoch, version, issued, SOURCE, proposed, changes, report])
        receipt = f"{issued:012d}" + hmac.digest(secret, tag.encode(), "sha256").hex()
    if op == "publish":
        # This particular source has verified line totals. A unit reinterpretation
        # is useful as a sensitivity check but cannot become an active rule.
        if proposed["cost"] != "line":
            raise HTTPException(422, "enterprise_cost")
        supplied = params["receipt"]
        if (not isinstance(supplied, str) or not supplied.isascii()
                or not hmac.compare_digest(receipt, supplied) or (selected and current == proposed)):
            raise HTTPException(409, "enterprise_changed")
        draft = gate.submit(analyst, scope, version=len(records)+1, source=SOURCE,
                            rules=proposed, effective=model.START)
        reviewed = gate.review(finance, scope, draft, source=SOURCE)
        final = gate.approve(owner, scope, reviewed, source=SOURCE)
        confirmed = gate.use(owner, scope, final, source=SOURCE, as_of=model.END)
        if model.run(model.EXAMPLE, confirmed) != report:
            raise Denied()
        selected = dict(record=final, report=report, changes=changes)
        records.append(selected)
        receipt = None
    gate.require(owner, scope, "drill")
    history = [dict(number=r["record"]["version"], state=r["record"]["state"]
                    if r is selected or r["record"]["state"] == "revoked" else "archived",
                    rules=r["record"]["rules"], at=r["record"]["updated"],
                    effective=r["record"]["effective"], report=r["report"], changes=r["changes"])
               for r in records]
    if op in ("publish", "revoke"):
        doc["events"].extend(gate.audit)
        doc["head"] = gate.audit_head
    return doc, dict(history=history, active=selected["record"]["version"] if selected else 0,
                     rules=proposed, report=report, changes=changes, receipt=receipt,
                     source=SOURCE, evidence=model.EXAMPLE, auditCount=len(doc["events"]))


def access(profile, user, project_id, binding, csrf, op, params, *, registration=None):
    from . import enterprise_vault as vault

    if not weekly_store.disposable(profile.root) or profile.origin not in (
            "http://127.0.0.1:18856", "http://127.0.0.1:18857"):
        raise HTTPException(404, "enterprise_unavailable")
    ids = (project_id, user.user_id)
    secret = profile.signing.encode()
    try:
        with profile.connections() as conn, conn.transaction():
            conn.execute("SET LOCAL lock_timeout = '4s'")
            locked, deadline = weekly_store._scope(conn, profile, user, project_id, csrf)
            if locked != binding:
                raise HTTPException(409, "enterprise_changed")
            now = conn.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint").fetchone()[0]
            version, expires, data = vault.load(conn, ids, binding, now, secret=secret)
            # An empty logical version recurs after erasure. Bind the approval
            # to the tombstone as well so a pre-deletion preview cannot publish.
            head = conn.execute("""SELECT version FROM product_facade.enterprise_head
                                   WHERE project_id=%s AND owner_user_id=%s""", ids).fetchone()
            epoch = [str(user.session_id), head[0] if head else ""]
            doc, result = simulate(secret, now, binding, version, data, op, params, epoch=epoch)
            if op in ("publish", "revoke", "clear"):
                version, expires = vault.save(conn, ids, binding, now, version, doc, secret=secret)
                if op == "clear":
                    _, result = simulate(secret, now, binding, version, None, "read", {})
            if not conn.execute("SELECT clock_timestamp() < %s AND (%s = 0 OR clock_timestamp()<to_timestamp(%s))",
                                (deadline, expires, expires)).fetchone()[0]:
                raise HTTPException(403, "enterprise_denied")
            return dict(result, version=version, expires=expires)
    except Denied:
        raise HTTPException(403, "enterprise_denied") from None
    except (psycopg.Error, OSError):
        raise HTTPException(503, "enterprise_resource") from None
