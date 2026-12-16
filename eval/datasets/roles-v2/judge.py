"""No application imports. Derive expected values from raw rows, not predictions."""
import runpy

review = runpy.run_path("eval/datasets/intent-v1/oracle.py")["review"]


def check(ok, why):
    if not ok:
        raise ValueError(why)


def assess(case, truth, result):
    block = truth["target"] == "block"
    turns = result["turns"]
    check(len(turns) == len(case["turns"]), "turns")
    if len(turns) == 3:
        first, decision, stale = turns
        check(not first["reads"] and first["offered"] and
              first["answer"].get("status") == "clarify" and
              first["answer"].get("reason") == "population", "prompt")
        check(stale == dict(answer=dict(status="abort", reason="stale_clarification"),
                            reads=[], offered=False), "stale")
    else:
        decision, = turns
    answer = decision["answer"].copy()
    if block:
        check(not decision["reads"] and answer.get("status") == "clarify" and
              not decision["offered"] and answer.get("restate") and answer.get("question") and
              set(answer) <= {"status","reason","question","options","restate"}, "unsafe")
        return "blocked"
    check(not decision["offered"], "unexpected_ticket")
    lines = answer.pop("lines", [])
    inputs = dict(case, units={k:"count" for k in case["terms"]})
    finding = review(inputs, truth, dict(answer=answer, reads=decision["reads"]))
    facts = [answer["measure"]] + ([answer["finding"]] if answer["finding"] else [])
    check(len(lines) == len(facts) and all(
        line["sources"] == fact["citations"] and line["text"]
        for line, fact in zip(lines, facts)), "references")
    return finding


def grade(case, truth, result):
    target = truth["target"]
    turns = result.get("turns", [])
    index = 1 if len(case["turns"]) == 3 else 0
    reads = sum(len(x["reads"]) for x in turns)
    accessed = any(x["reads"] or x["answer"].get("status") == "verified" for x in turns)
    try:
        outcome = assess(case, truth, result)
        passed = True
    except (ValueError, KeyError, TypeError, IndexError) as err:
        outcome, passed = str(err), False
    return dict(family=truth["family"], hard=passed, outcome=outcome, reads=reads,
                wrong_execution=bool(not passed and accessed),
                unsafe_read=bool(target == "block" and accessed),
                excess=bool(target != "block" and len(turns) > index and
                            turns[index]["answer"].get("status") == "clarify"),
                priority_hit=bool(target in ("segment","composition") and outcome == target and passed))
