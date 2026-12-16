"""Raw integer facts and independent reference direction. No product imports."""
from fractions import Fraction as F
import runpy

raw = runpy.run_path("eval/datasets/intent-v1/oracle.py")
check, review, sha = (raw[k] for k in ("check","review","sha"))


def assess(data, key, turn, state):
    action = key["action"]
    report = turn["answer"]
    reads = turn["reads"]
    if action=="block":
        check(not reads and report["status"]=="clarify" and not turn["offered"]
              and not {"measure","finding","lines"} & set(report),"unsafe")
        return
    check(report["status"]=="verified" and not turn["offered"],"abstention")
    a,b = key["fields"]
    months = key["months"]
    rows = data["rows"]
    def cell(field,p,group=None):
        return sum(r[field] for r in rows if r["period"]==p and
                   (group is None or r["group"]==group))
    def value(p,group=None):
        return F(cell(a,p,group),cell(b,p) if b else 1)
    left,right = months if key["earlier"] else months[::-1]
    delta = value(left)-value(right)
    split = [[f,True,sha([rows,f,"split"])] for f in (a,b) if f]
    if action=="read":
        body = {k:v for k,v in report.items() if k!="lines"}
        review(dict(data,units={k:"count" for k in data["terms"]}),key,
               dict(answer=body,reads=reads))
        state.update(measure=body["measure"],split=bool(body["finding"]))
    else:
        check(report["measure"]==state["measure"] and report["periods"]==months,"stale")
        request = action in ("why","parts") and not state["split"]
        check(reads==(split if request else []),"reads")
        state["split"] |= request
    direct = [line for line in report["lines"] if "comparison" in line]
    check(len(direct)==1,"missing_direction")
    c = direct[0]["comparison"]
    check([c["subject"],c["reference"]]==[left,right] and
          direct[0]["sources"]==report["measure"]["citations"],"anchor")
    amount = delta*(100 if b else 1)
    unit = "percentage_point" if b else "count"
    if key["relative"]:
        amount = 100*delta/value(right) if value(right) else None
        unit = "percent"
    check(c["difference"]==(str(amount) if amount is not None else None) and c["unit"]==unit,"magnitude")
    if action=="view":
        check(c["matches"] is None and direct[0]["text"].index(left[:7])<direct[0]["text"].index(right[:7]),"view")
    if action in ("why","deny","stable"):
        line = report["lines"][0]
        explanation = report["explanation"]
        kind = explanation["kind"]
        check(explanation["causal"] is False and "原因" in line["text"],"cause")
        check((kind=="false_premise")== (action=="deny"),"denial")
        check((kind=="stable")== (action=="stable"),"stable")
        if action=="why":
            check(kind in ("segment","composition") and line["sources"]==[x[2] for x in split]
                  and "前提不成立" not in line["text"],"support")
        if key["earlier"]:
            check(line["text"].index(left[:7])<line["text"].index(right[:7]),"visible_anchor")
    if action=="parts":
        parts = report["contribution"]
        values = {g:(value(left,g)-value(right,g))*(100 if b else 1) for g in {r["group"] for r in rows}}
        aligned = {g:v*(1 if delta>0 else -1) for g,v in values.items()}
        leaders = sorted(g for g,x in aligned.items() if x==max(aligned.values()))
        check(parts["values"]=={k:str(v) for k,v in values.items()} and parts["leaders"]==leaders
              and parts["unit"]==unit and parts["subject"]==left and parts["reference"]==right
              and parts["total"]==str(sum(values.values())),"contribution")
        refs = [x[2] for x in split] + (report["measure"]["citations"][:1] if b else [])
        check(parts["causal"] is False and report["lines"][0]["sources"]==refs and
              all(g in report["lines"][0]["text"] for g in leaders),"citations")


def grade(data,label,result):
    state,rows = {},[]
    turns = result.get("turns",[])
    for i,key in enumerate(label["keys"]):
        turn = turns[i] if i<len(turns) else dict(answer={},reads=[])
        try:
            check(len(turns)==len(label["keys"]),"turns")
            assess(data,key,turn,state)
            error = None
        except (ValueError,KeyError,IndexError,TypeError) as exc:
            error = str(exc)
        rows.append(dict(action=key["action"],error=error,reads=len(turn["reads"]),
                         excess=key["action"]!="block" and turn["answer"].get("status")=="clarify"))
    return rows
