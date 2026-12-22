"""Obligations over typed tokens, independent of the proposal's choice of spans."""
import re

from backend.planning.span_mock import tokens
from backend.planning.span_plan import ScopeRef
from .reader import check


def obligations(index,text,count,follow):
    words,edit,rest = tokens(text)
    kinds = [k for k,_,_ in words]
    labels = [i for i,k in enumerate(kinds) if k=="label"]
    if not labels or "stop" in kinds or not (rest or "only" in kinds or "limit" in kinds):
        return None
    # A single contiguous operand is mandatory. Unclaimed text, predicates,
    # dates and domain-dependent words cannot be silently erased.
    first,last = labels[0],labels[-1]
    if last-first+1!=len(labels):
        return None
    lo,hi = words[first][1],words[last][2]
    if not re.fullmatch(r"[\w-]+(?: +[\w-]+)*",text[lo:hi]) or re.search(r"\d{4}",text):
        return None
    if any(kinds.count(k)>1 for k in ("forecast","orders","limit","pair")):
        return None
    owners = {"forecast","orders"}.intersection(kinds)
    if ("pair" in kinds or "global" in kinds) and not owners:
        owners.add("all")
    if len(owners)!=1 or ("pair" in kinds and "all" not in owners):
        return None
    # A restriction can precede a task or a geographic operand. Distinguish
    # those by the actual operand boundary, not by proximity to 'only'.
    focus = any(k=="only" and j<first and j and kinds[j-1]=="forecast"
                and text[b:lo].strip() in ("for","in")
                for j,(k,a,b) in enumerate(words))
    if owners=={"forecast"} and not focus and not any(k in kinds for k in ("source","area","action","limit")):
        return None
    if "all" not in owners and "global" in kinds:
        return None
    # "only for the forecast" qualifies the owner, not the source.
    if not rest and not focus and "limit" not in kinds:
        markers = [j for j,k in enumerate(kinds) if k=="only"]
        if all(text[words[j][1]:].startswith(("only for ","only in ")) or
               (j+1<len(kinds) and kinds[j+1] in ("forecast","orders","pair")) for j in markers):
            # An explicitly typed area remains source evidence even when
            # exclusivity applies to the target rather than its sibling.
            if not ("area" in kinds and "action" in kinds and owners!={"all"}
                    and text[words[markers[0]][1]:].startswith(("只","仅"))):
                return None
    if "limit" in kinds and not any(k in kinds for k in ("only","action","area","task","source","pair")):
        return None
    check("pair" not in kinds or count==2,"clarify")
    check(not edit or follow,"clarify")
    return ScopeRef(source=index,start=lo,end=hi,target=owners.pop(),
                    polarity="only",replace=edit,complement=rest)
