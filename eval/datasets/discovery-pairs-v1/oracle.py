"""No runtime imports. Rebuild facts and citations from original integer rows."""
import hashlib
import json


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def check(ok, error):
    if not ok:
        raise ValueError(error)


def grade(case, answer):
    data = case["input"]
    rows, periods = data["rows"], data["periods"]
    if case["task"] == "missing":
        check(set(periods) - {r["period"] for r in rows} and
              set(answer) == {"status", "reason", "trace"} and
              (answer["status"], answer["reason"]) == ("clarify", "missing_period"), "missing")
        return []
    check(set(answer) == {"status", "periods", "facts", "interpretation", "evidence_sha256"}
          and answer["status"] == "verified" and answer["periods"] == periods[-2:], "shape")
    truth = {}
    for name, unit in data["units"].items():
        start, end = [sum(r[name] for r in rows if r["period"] == p) for p in periods[-2:]]
        d = end - start
        receipt = sha([rows, name, "series"])
        direction = "down" if start > end else "up" if start < end else "flat"
        body = dict(kind="series", metrics=[name], unit=unit, segment="", parents=[],
                    receipts=[receipt], before=str(start), after=str(end), delta=str(d),
                    direction=direction, signal="insufficient_history", score=None)
        evidence = sha([sha(rows), data["question"], periods, body])[:20]
        change = f"减少 {-d} {unit}" if d < 0 else f"增加 {d} {unit}" if d > 0 else "持平"
        truth[evidence] = (name, d, dict(id=evidence, receipt=receipt,
            text=f"{name} 从 {start} 变为 {end} {unit}，{change}。"))
    ids = [f["id"] for f in answer["facts"]]
    check(len(ids) == len(set(ids)) == 2 and all(i in truth for i in ids), "ids")
    check(answer["facts"] == [truth[i][2] for i in ids], "facts")
    if case["target"]:
        check(truth[ids[0]][0] == case["target"], "lead")
    product = truth[ids[0]][1] * truth[ids[1]][1]
    if case["task"] == "open":
        check(product < 0, "divergence")
    message = {
        -1: "两项指标走势相反。建议按相同分组复核变化，确认差异集中在哪些组。",
        0: "至少一项指标持平。建议检查统计精度和数据更新频率。",
        1: "两项指标变化方向一致。建议复核历史周期，检查这种变化是否持续。",
    }[(product > 0) - (product < 0)]
    check(answer["interpretation"] == dict(ids=ids, text=message+"仅凭两期变化无法判断因果关系。"),
          "interpretation")
    return sorted(ids)
