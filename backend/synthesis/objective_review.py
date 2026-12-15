"""Offline review only. Explicit business rules precede generated suggestions."""
import re
from .decision_lab import analyze, baseline
from .response_review import check


def objective_plan(domain,intent,groups,goal):
    high,low,facts=analyze(domain,groups)
    result=baseline(domain,intent,groups)
    reverse=facts["normalized"][-1]=="reverse"
    if intent=="audit":
        check(goal=="verify","policy","objective")
        result["format"]="evidence_note"
    elif domain=="late":
        check(goal in ("reduce_count","reduce_rate"),"policy","objective")
        if goal=="reduce_rate" and reverse:
            result.update(action="review_rate",focus=low.region)
        result["format"]="action_note"
    else:
        check(goal in ("inspect_ranking","verify"),"policy","objective")
        if goal=="verify":
            result["action"]="check_grain"
        result["format"]="action_note"
    return result


def flags(prose,relation):
    """Conservative Chinese lexical cues. No automatic acceptance on empty flags."""
    check(relation in ("equal","aligned","reverse"),"review","relation")
    tie=bool(re.search(r"行均值(?:均为|相同|相等|并列|持平|一样)|均值打平",prose))
    aligned=bool(re.search(r"排序(?:与总营收)?一致|排名一致|同向",prose))
    clean=re.sub(r"(?:没有|未出现|未发生|未|没有发生|并未)反转","",prose)
    reverse=bool(re.search("反转|排序相反|方向相反",clean))
    signals={k for k,v in (("equal",tie),("aligned",aligned),("reverse",reverse)) if v}
    issues=[]
    if signals-{relation}:
        issues.append("relation_conflict")
    if relation not in signals:
        issues.append("relation_unclear")
    if re.search("可能|是否|确认",prose):
        issues.append("review_hypothesis")
    if re.search("保证|必然|一定是|肯定是|完全由于",prose):
        issues.append("unsupported_certainty")
    return issues
