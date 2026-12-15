"""Evidence-bound two-series explanations for authorized Discovery reads."""
from fractions import Fraction

from .core import digest, explore, need


def _explain(question, catalog, source, result):
    if result["status"] != "verified":
        return result
    need(source.identity() == result["scope"], "authorization_changed")
    claims = result["claims"]
    need(len(claims) == 2 and all(c["kind"] == "series" for c in claims),
         "pair_required", "quarantine")
    need(claims[0]["metrics"] != claims[1]["metrics"], "duplicate_metric")
    need(catalog.required is None or claims[0]["metrics"] == [catalog.required],
         "objective_not_lead", "quarantine")
    facts = []
    directions = []
    for claim in claims:
        name, = claim["metrics"]
        need(name in dict(catalog.units) and not claim["segment"] and not claim["parents"],
             "series_scope")
        # Re-read the authorized series. Never use narrative or numerical
        # content from the proposed layout as an input to the explanation.
        matrix, receipt = source.read(name, False, catalog)
        need(source.identity() == result["scope"], "authorization_changed")
        need(set(matrix) == {""} and len(matrix[""]) == len(catalog.periods), "coverage")
        values = matrix[""]
        before, after = map(Fraction, values[-2:])
        delta = after - before
        direction = "up" if delta > 0 else "down" if delta < 0 else "flat"
        unit = dict(catalog.units)[name]
        expected = dict(unit=unit, receipts=[receipt], before=str(before), after=str(after),
                        delta=str(delta), direction=direction)
        need(all(claim[k] == v for k, v in expected.items()), "evidence_changed")
        body = {k: v for k, v in claim.items() if k != "id"}
        need(claim["id"] == digest([result["scope"], question, catalog.periods, body])[:20],
             "claim_identity")
        change = {"up": "增加", "down": "减少", "flat": "持平"}[direction]
        amount = "" if not delta else f" {abs(delta)} {unit}"
        facts.append(dict(id=claim["id"], receipt=receipt,
                          text=f"{name} 从 {before} 变为 {after} {unit}，{change}{amount}。"))
        directions.append(direction)
    opposite = set(directions) == {"up", "down"}
    if opposite:
        comment = "两项指标走势相反。建议按相同分组复核变化，确认差异集中在哪些组。" if catalog.segments else (
            "两项指标走势相反。建议复核更长时间窗口，检查这种差异是否持续。")
    elif "flat" in directions:
        comment = "至少一项指标持平。建议检查统计精度和数据更新频率。"
    else:
        comment = "两项指标变化方向一致。建议复核历史周期，检查这种变化是否持续。"
    need(source.identity() == result["scope"], "authorization_changed")
    return dict(status="verified", periods=list(catalog.periods[-2:]), facts=facts,
                interpretation=dict(ids=[c["id"] for c in claims],
                                    text=comment + "仅凭两期变化无法判断因果关系。"),
                evidence_sha256=digest(result))


def explore_brief(question, catalog, source, mock):
    return _explain(question, catalog, source, explore(question, catalog, source, mock))


def read_brief(session, execution_id, question):
    """Use only a server-owned session. read() rechecks the durable commitment."""
    return _explain(question, session.catalog, session.source, session.read(execution_id, question))
