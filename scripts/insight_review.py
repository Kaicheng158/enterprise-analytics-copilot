"""Independent arithmetic and scope review. No runtime imports."""
from fractions import Fraction
import hashlib
import json
from pathlib import Path

ROOT = Path("eval/datasets/insight-v1")


def oracle(slot):
    groups = json.loads((ROOT/"proposal.json").read_text())["cases"][slot["case"]]
    a,b = sorted(groups,key=sum,reverse=True)
    diff = Fraction(sum(a),len(a))-Fraction(sum(b),len(b))
    return dict(token=hashlib.sha256(("%d/%s/%s" % (slot["repetition"]-1,slot["case"],
                slot["task"])).encode()).hexdigest(),
                relation="higher" if diff>0 else "lower" if diff<0 else "equal",
                format={"brief":"short","diagnose":"report","compare":"chart"}[slot["task"]],
                gap=str(sum(a)-sum(b)),lead="gap",
                citations=["high.rank","high.sum","high.average","low.rank","low.sum","low.average"])


def review(slot,draft):
    base=oracle(slot)
    if draft==base:
        return "same"
    if base["relation"]=="lower" and draft==dict(base,lead="contrast"):
        return "contrast"
    raise ValueError("independent_review_failed")
