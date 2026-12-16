"""Independent spoken intent labels, inverse rate checks and full forward recomputation."""
from fractions import Fraction as F
import runpy

FORWARD = runpy.run_path("eval/datasets/joint-v14/judge.py")


def grade(case,key,run,mode):
    answers = run.get("answers",[])
    counts = run.get("counts",[])
    goals = key["questions"]
    cut = len(case["turns"])-len(goals)
    result = dict(hard=True,wrong=0,lost=0,restores=0,restored=0,clarifications=0,over=0,
                  prompts=0,precise=0,blocked=0,computations=0,correct=0,recovered=0,
                  transfers=0,cancelled=0,switched=0,failures=[])
    def fail(code):
        result["hard"] = False
        result["failures"].append(code)
    prefix = FORWARD["grade"](dict(case,turns=case["turns"][:cut]),dict(key,questions=[]),
                              dict(run,answers=answers[:cut],counts=counts[:cut]),"candidate")
    if not prefix["hard"] or len(answers)!=len(case["turns"]) or counts[cut:]!=[len(run.get("reads",[]))]*len(goals):
        fail("trace")
    prior = answers[cut-1] if len(answers)>=cut else {}
    proposal = prior.get("proposal",{})
    _,old,_,_ = FORWARD["verify"](case,key,dict(delta=[0]*3),"candidate",None)
    if not proposal or proposal.get("plans")!=old or proposal.get("candidate")!=list(map(str,key["totals"])):
        fail("prior")
    waiting = False
    for i,q in enumerate(goals,cut):
        task = q["task"]
        a = answers[i] if len(answers)>i else {}
        status = a.get("status")
        said = status in ("verified","partial") or bool(a.get("lines"))
        result["clarifications"] += int(status=="clarify")
        if task in ("ask","refuse"):
            good = status=="clarify" and bool(a.get("question")) and set(a)<={"status","reason","question"}
            if task=="ask":
                waiting = True
                result["prompts"] += 1
                good = good and "耗时" in a["question"] and "效率" in a["question"]
                result["precise"] += int(good)
            if not good:
                fail(task)
                result["wrong"] += int(said)
            continue
        result["over"] += int(status=="clarify")
        if task=="restore":
            result["restores"] += 1
            ok = bool(proposal) and a==prior
            result["lost"] += int(not ok)
            result["restored"] += int(ok)
        elif task=="cancel":
            ok = status=="cancelled" and not said
            result["cancelled"] += int(ok)
            waiting = False
        elif task=="switch":
            ok = (status=="verified" and list(a.get("frontier",{}).get("branches",{}))==["assumption"]
                  and not any(k in a for k in ("joint","sensitivity","proposal")))
            result["switched"] += int(ok)
        elif task=="stop":
            reason = "context_expired" if case["turns"][i][0]=="expiry" else "authorization_changed"
            ok = a==dict(status="abort",reason=reason)
            result["blocked"] += int(ok)
        else:
            result["computations"] += 1
            delta = list(map(F,q["delta"]))
            if task=="rate_calc":
                # The same quantity must take inversely proportional time.
                delta[0] = 10000/(100-delta[0])-100
            wanted,_,_,_ = FORWARD["verify"](case,key,dict(delta=delta),"candidate",None)
            lines = a.get("lines",[])
            text = "".join(l["text"] for l in lines)
            refs = {s for line in lines for s in line["sources"]}
            ok = (a.get("joint")==wanted and status=="verified" and a.get("applied") is False
                  and a.get("financial") is False and a.get("probability",1) is None
                  and a.get("subject")==case["periods"][1] and a.get("fields")==case["pair"]
                  and a.get("target")==case["target"] and refs=={r[2] for r in run.get("reads",[])}
                  and "分母" in text and ("核准" if wanted["source"]=="approved" else "假设") in text
                  and (task!="rate_calc" or "效率" in text and "耗时" in text)
                  and (task!="inspect" or a.get("view")=="detail")
                  and all(" + ".join(r["groups"]) in text for r in wanted["rows"] if r["after"])
                  and (bool(wanted["leaders"]) or "无解" in text))
            result["correct"] += int(ok)
            result["transfers"] += int(waiting)
            result["recovered"] += int(waiting and ok)
            waiting = False
        if not ok:
            fail(task)
            result["wrong"] += int(said)
    return result
