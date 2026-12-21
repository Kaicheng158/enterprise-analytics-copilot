"""Server-side grounding for a narrow, replaceable source-selection planner."""
import re

from backend.planning.table_scope import ScopePlanner, ScopeRequest, decode
from backend.planning.validation import canonical_plan_sha256
from . import region_scope as sg
from .investigation import normalized
from .reader import Stop, check

# Reserve whole candidate clauses. A partial match is not permission to
# discard a negation, trailing condition, or an algorithm requirement.
CUE = re.compile(r"(?:只|仅)(?:核算|算|纳入|计(?!算|入))|"
                 r"\band (?:no other\b|nothing else\b)|"
                 r"\b(?:use|consider|include|count|keep|take) .+ (?:alone|exclusively)\b")
GLOBAL = rf"{sg.ALL}|both of (?:these|those) (?:tasks|analyses|calculations|computations|metrics|results|objectives|questions|items|reports)|(?:the )?two (?:tasks|analyses|metrics|calculations)"
ROLES = (("all", GLOBAL), ("forecast", sg.LOCAL+"|此次预测"), ("orders", sg.ORDERS))
ACTIONS = (r"(?:只|仅)(?:算|核算|纳入|计)\s*(?P<zh>.+)|"
           r"(?:use|consider|include|count|keep|take) (?P<en>.+?) "
           r"(?:alone|exclusively|and nothing else|and no other (?:regions?|markets?|areas?|countries|country))")
FORMS = [(key,re.compile(rf"{sg.PREFIX}(?:{role}){sg.SEPARATOR}(?:{ACTIONS})"))
         for key,role in ROLES]


def candidate(text, planner=None):
    from backend.planning.span_plan import Planner
    if isinstance(planner, Planner):
        from .span_validation import applies
        if applies(text):
            return True
    value = normalized(text)
    if re.search(r" exclusively (?:for|in) ", value):
        return False  # SG handles an explicit trailing owner.
    return CUE.search(value)


def ground(result, original, selection, follow):
    text = normalized(original).strip(" .。?!？！")
    correction = bool(sg.REPLACE.match(text))
    check(selection.replace == correction and (follow or not correction), "clarify")
    text = sg.REPLACE.sub("",text,count=1).strip()
    matches = [(role,m) for role,pattern in FORMS if (m:=pattern.fullmatch(text))]
    check(len(matches)==1, "clarify")
    target, match = matches[0]
    value = (match["zh"] or match["en"]).strip()
    check(selection.target == target and selection.argument == value and "@" not in value, "clarify")
    return resolve(result,target,value,selection.operation,text,match["en"])


def resolve(result,target,value,operation,text,english):
    value = re.sub(r"\s+(?=地区|区域|市场|地域|国家)", "", value)
    groups = {r[1] for r in result.get("cells", ()) if r[1] and r[1]!="∅"}
    # Match full operands before ranking labels. A longer name may
    # accidentally consume the first character of a geographic suffix.
    hits = [g for g in groups if sg.complete_label(value,g)]
    if len(hits)==1:
        group = hits[0]
        return dict(target=target, op=operation, group=group)
    check(target!="all", "clarify")
    untyped_method = target=="forecast" and english and not (
        sg.GEOGRAPHY.search(value) or re.search(r"no other (?:region|market|area|countr)",text))
    return dict(target=target,pending=True,sealed=bool(
        untyped_method or hits or not sg.replaceable(value,groups)))


def verify(result, nodes, instructions, planner: ScopePlanner, revision, recheck, *, follow=False):
    # The existing compiler owns task boundaries, methods, horizons and
    # links. A candidate may only add validated selector dependencies.
    check(nodes and all(not n["parents"] and not n["link"] for n in nodes), "clarify")
    request = ScopeRequest(objectives=tuple(n["title"] for n in nodes),
                           instructions=tuple(instructions), follow=follow, revision=revision)
    from backend.planning.span_plan import Planner
    if isinstance(planner, Planner):
        from . import span_validation
        return span_validation.verify(result,nodes,request,planner,recheck)
    try:
        proposal = decode(planner.propose(request.model_copy(deep=True)))
    except Exception:
        raise Stop("clarify") from None
    check(proposal.request==canonical_plan_sha256(request) and proposal.revision==revision
          and len(proposal.goals)==len(nodes) and len(proposal.selectors)==len(instructions), "clarify")
    rules = [ground(result,text,s,follow) for text,s in zip(instructions,proposal.selectors)]
    for instruction in instructions:
        check(not re.search(r"\beither\b", normalized(instruction)), "clarify")
        if re.search(r"\b(?:both|two)\b|两项|两者|两个", normalized(instruction)):
            check(len(nodes)==2, "clarify")
    for node, goal in zip(nodes,proposal.goals):
        forecast = sg.applies(node,"forecast")
        check(forecast != sg.applies(node,"orders"), "clarify")
        check(goal.metric == ("gmv_forecast" if forecast else "average_order_value"), "clarify")
        required = tuple(i for i,r in enumerate(rules) if sg.applies(node,r["target"]))
        check(goal.depends_on==required, "clarify")
    bound = sg.bind(nodes,rules,follow=follow,replace=all(s.replace for s in proposal.selectors))
    if recheck:
        recheck()
    return bound, dict(policy=request.policy, digest=canonical_plan_sha256(proposal))
