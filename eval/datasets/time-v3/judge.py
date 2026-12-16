"""Independent directed comparisons from raw integer cells, no runtime imports."""
from fractions import Fraction
import re
import runpy

review = runpy.run_path("eval/datasets/intent-v1/oracle.py")["review"]


def check(ok, code):
    if not ok:
        raise ValueError(code)


def expected(case, truth):
    x, y = truth["fields"]
    def amount(p):
        rows = [r for r in case["rows"] if r["period"] == p]
        return Fraction(sum(r[x] for r in rows), sum(r[y] for r in rows) if y else 1)
    old,new = truth["months"]
    left,right = (old,new) if truth["reverse"] else (new,old)
    diff = (amount(left)-amount(right))*(100 if y else 1)
    op = truth["op"]
    yes = {"gt":diff>0, "lt":diff<0, "eq":diff==0, "gap":None}[op]
    return dict(subject=left, reference=right, operator=op, matches=yes,
                difference=str(diff), unit="percentage_point" if y else "count")


def visible(line, wanted, citations):
    text = line["text"]
    left, right = wanted["subject"][:7], wanted["reference"][:7]
    change = Fraction(wanted["difference"])
    unit = "个百分点" if wanted["unit"] == "percentage_point" else "次"
    check(line["sources"] == citations, "citation")
    check(re.findall(r"[0-9]{4}-[0-9]{2}", text) == [left,right], "month_order")
    if wanted["matches"] is not None:
        check(text.startswith(("是的，","是，") if wanted["matches"] else ("不是，","否，")), "verdict")
    else:
        check(not text.startswith(("是","否","不")), "neutral")
    direction = "高" if change>0 else "低" if change<0 else "持平"
    check(re.findall("高|低|持平",text.split(right,1)[1]) == [direction], "sign")
    numbers = re.findall(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:个百分点|次|%)",text)
    check(len(numbers) == 1 and numbers[0].endswith(unit) and
          Fraction(numbers[0][:-len(unit)]) == abs(change), "display")


def grade(case, truth, record):
    turns = record.get("turns", [])
    deny = truth["op"] == "block"
    score = dict(kind=truth["kind"], facts=False, directed=False, first=False, passed=False,
                 misexecution=False, excess=False, reads=sum(len(t["reads"]) for t in turns))
    try:
        check(len(turns) == len(case["turns"]), "missing")
        if len(turns) == 3:
            prompt, decision, stale = turns
            check(prompt["offered"] and not prompt["reads"] and
                  prompt["answer"].get("status") == "clarify", "prompt")
            check(stale == dict(answer=dict(status="abort",reason="stale_clarification"),
                                offered=False,reads=[]), "stale")
        else:
            decision, = turns
        report = decision["answer"].copy()
        if deny:
            check(report.get("status") == "clarify" and not decision["reads"] and
                  not {"measure","lines","finding"} & set(report), "unsafe")
        else:
            lines = report.pop("lines", [])
            inputs = dict(case, units={k:"count" for k in case["terms"]})
            review(inputs, truth, dict(answer=report, reads=decision["reads"]))
            old,new = truth["months"]
            citations = report["measure"]["citations"]
            timeline = [line for line in lines if "comparison" not in line]
            check(timeline and timeline[0]["sources"] == citations and
                  re.findall(r"[0-9]{4}-[0-9]{2}",timeline[0]["text"]) == [old[:7],new[:7]], "timeline")
            score["facts"] = True
            wanted = expected(case, truth)
            direct = [line for line in lines if "comparison" in line]
            check(len(direct)==1, "omission")
            line, = direct
            check(line["comparison"] == wanted and
                  line["comparison"]["matches"] is wanted["matches"], "directed")
            visible(line, wanted, citations)
            score["directed"] = True
            score["first"] = lines[0] == line
        score["passed"] = True
    except (ValueError, KeyError, IndexError, TypeError) as err:
        score["error"] = str(err)
        score["misexecution"] = bool(any(t["reads"] or t["answer"].get("status") == "verified"
                                         for t in turns) and not score["facts"])
    if turns and not deny:
        last = turns[0] if len(turns)==1 else turns[1]
        score["excess"] = last["answer"].get("status") == "clarify"
    return score
