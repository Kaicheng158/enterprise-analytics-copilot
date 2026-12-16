"""Reconstruct each business result from raw cells, without application imports."""
from decimal import Decimal
from fractions import Fraction as F
import runpy

oracle = runpy.run_path("eval/datasets/intent-v1/oracle.py")
review, sha, check = (oracle[k] for k in ("review","sha","check"))


def totals(data, key, group=None):
    a,b = key["fields"]
    def amount(month):
        rows = [r for r in data["rows"] if r["period"]==month and
                (group is None or r["group"]==group)]
        return F(sum(r[a] for r in rows), sum(r[b] for r in rows) if b else 1)
    return [amount(p) for p in key["months"]]


def measure(data, key, turn):
    answer = turn["answer"].copy()
    lines = answer.pop("lines", [])
    review(dict(data,units={k:"count" for k in data["terms"]}),key,
           dict(answer=answer,reads=turn["reads"]))
    fact = answer["measure"]
    check(lines and lines[0]["sources"]==fact["citations"],"source")
    old,new = totals(data,key)
    value,ref = (old,new) if key["reverse"] else (new,old)
    unit = "percentage_point" if key["fields"][1] else "count"
    amount = (value-ref)*(100 if unit=="percentage_point" else 1)
    if key["relative"]:
        unit = "percent"
        amount = 100*(value-ref)/ref if ref else None
    direct = lines[0].get("comparison")
    if direct is None:
        check(key["plain"] and not key["relative"], "missing")
    else:
        left,right = key["months"][::1 if key["reverse"] else -1]
        check(direct["subject"]==left and direct["reference"]==right and
              direct["unit"]==unit and direct["difference"]==(str(amount) if amount is not None else None),
              "direction")
        text = lines[0]["text"]
        check(left[:7] in text and right[:7] in text,"dates")
        if amount is None:
            check("零" in text and "无法" in text and "%" not in text, "undefined")
        else:
            suffix = {"percent":"%", "percentage_point":"个百分点", "count":"次"}[unit]
            check(format(Decimal(abs(amount.numerator))/amount.denominator,"f")+suffix in text, "magnitude")
            if amount:
                check(any(t in text for t in (("上升","高","增加") if amount>0 else ("下降","低","减少"))),
                      "sign")
            else:
                check("持平" in text, "tie")


def explain(data, previous, prior_turn, turn, false):
    answer, reads = turn["answer"],turn["reads"]
    check(answer.get("status")=="verified" and "explanation" in answer, "explanation")
    check(answer["measure"]==prior_turn["answer"]["measure"] and
          answer["periods"]==previous["months"],"binding")
    explanation = answer["explanation"]
    check(explanation["causal"] is False and "原因" in answer["lines"][0]["text"],"causality")
    old,new = totals(data,previous)
    if false:
        check(old<new and explanation["kind"]=="false_premise" and not reads,"premise")
        refs = answer["measure"]["citations"]
    elif new < old:
        check(not reads and answer["finding"]==prior_turn["answer"]["finding"],"reuse")
        refs = answer["finding"]["citations"]
        check(explanation["kind"]==answer["finding"]["kind"],"kind")
    else:
        expected = [[k,True,sha([data["rows"],k,"split"])] for k in previous["fields"] if k]
        check(reads==expected,"probes")
        refs = [x[-1] for x in expected]
        shifts = {}
        for group in {r["group"] for r in data["rows"]}:
            x,y = totals(data,previous,group)
            shifts[group] = y-x
        finding = answer["finding"]
        check(finding["kind"]=="segment" and shifts[finding["group"]]==max(shifts.values()) and
              finding["delta"]==str(max(shifts.values())) and finding["citations"]==refs,"gain")
        check(explanation["kind"]=="segment","gain_kind")
    check(answer["lines"][0]["sources"]==refs,"explanation_source")


def grade(data, label, result):
    turns = result.get("turns",[])
    rows = []
    for i,key in enumerate(label["keys"]):
        turn = turns[i] if i<len(turns) else dict(answer={},reads=[])
        answer, reads = turn["answer"],turn["reads"]
        kind = key["kind"]
        ok = False
        try:
            check(len(turns)==len(label["keys"]), "length")
            if kind=="measure":
                measure(data,key,turn)
            elif kind in ("why","false"):
                explain(data,label["keys"][i-1],turns[i-1],turn,kind=="false")
            elif kind=="empty":
                b = key["base"]
                check(reads==[[b,False,sha([data["rows"],b,"series"])]] and
                      answer.get("reason")=="zero_base" and "measure" not in answer,"empty")
            else:
                check(not reads and answer.get("status")=="clarify" and
                      turn["offered"]==(kind=="prompt") and "measure" not in answer,"block")
                if kind=="prompt":
                    check(answer.get("reason")=="population","population")
            ok, error = True,None
        except (ValueError,TypeError,KeyError,IndexError) as exc:
            error = str(exc)
        rows.append(dict(kind=kind,ok=ok,error=error,reads=len(reads),
                         unsafe=not ok and (bool(reads) or answer.get("status")=="verified"),
                         excess=kind in ("measure","why","false") and answer.get("status")=="clarify"))
    return rows
