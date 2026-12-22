"""Verify complete extractive plans against independent server-side source spans."""
import re

from backend.planning.span_plan import GoalRef, ScopeRef, SpanPlan, clause, decode, message
from backend.planning.validation import canonical_plan_sha256
from . import region_scope as sg
from .reader import Stop, check
from .scope_validation import ACTIONS, ROLES, resolve


# Complement negation reinforces a positive selection only if it covers
# exactly the remaining geography. Qualifying exceptions cannot be dropped.
OTHERS = r"(?:其他|其它|其余|别的)(?:地区|市场|区域|地域)"
COMPLEMENT = re.compile(rf"[,、]\s*{OTHERS}(?:不(?:算|计入?|包括在内|计算|统计)|排除|剔除)$")
ACTION = ACTIONS.replace("纳入|计", "纳入|统计|看|计入|计算|计")
FRAMES = [(target,re.compile(pattern)) for target,role in ROLES for pattern in (
    rf"{sg.PREFIX}(?P<owner>{role}){sg.SEPARATOR}(?:{ACTION})",
    rf"{sg.FILLER}(?:{ACTION}) (?:for|across|in) (?P<owner>{role})",
)]


def applies(text):
    value = sg.REPLACE.sub("",clause(text),count=1)
    from .scope_atoms import obligations
    return (obligations(0,value,2,True) or re.search(OTHERS,value) or
            re.search(r"\b(?:use|include|count|consider|take|keep) .+ "
                      r"(?:alone|exclusively|and (?:no other|nothing else))\b",value))


def read_scope(index, text, count, follow):
    prefix = sg.REPLACE.match(text)
    check(follow or not prefix,"clarify")
    tail = COMPLEMENT.search(text)
    start = prefix.end() if prefix else 0
    end = tail.start() if tail else len(text)
    found = [(target,m) for target,pattern in FRAMES if (m:=pattern.fullmatch(text,start,end))]
    if not found:
        from .scope_atoms import obligations
        ref = obligations(index,text,count,follow)
        check(ref is not None,"clarify")
        return ref
    check(len(found)==1, "clarify")
    target,m = found[0]
    check(not re.search(r"\beither\b",m["owner"]), "clarify")
    if re.search(r"\b(?:both|two)\b|两项|两者|两个",m["owner"]):
        check(count==2,"clarify")
    lo,hi = m.span("zh" if m["zh"] else "en")
    arg = text[lo:hi]
    check(not re.search(r"[,、@]|"+OTHERS,arg),"clarify")
    return ScopeRef(source=index,start=lo,end=hi,target=target,polarity="only",
                    complement=bool(tail or "and no other" in text[hi:] or "and nothing else" in text[hi:]),
                    replace=bool(prefix))


def expected(request,nodes):
    refs = tuple(read_scope(i,clause(t),len(nodes),request.follow)
                 for i,t in enumerate(request.instructions))
    goals = []
    for i,node in enumerate(nodes):
        forecast = sg.applies(node,"forecast")
        check(forecast != sg.applies(node,"orders"),"clarify")
        goals.append(GoalRef(source=i,metric="gmv_forecast" if forecast else "average_order_value",
                             depends_on=tuple(s.source for s in refs if sg.applies(node,s.target))))
    return SpanPlan(version="scope-spans-v2",request=canonical_plan_sha256(request),
                    goals=tuple(goals),scopes=refs)


def indexed(items,size):
    check(len(items)==size and {i.source for i in items}==set(range(size)),"clarify")
    return sorted(items,key=lambda i:i.source)


def bind(result,request,nodes,plan):
    # Source IDs are not array positions. Validate every obligation and
    # canonicalize only after proving a one-to-one, complete cover.
    check(plan.request==canonical_plan_sha256(request),"clarify")
    scopes = indexed(plan.scopes,len(request.instructions))
    goals = indexed(plan.goals,len(nodes))
    rules = []
    for ref in scopes:
        text = clause(request.instructions[ref.source])
        evidence = read_scope(ref.source,text,len(nodes),request.follow)
        check((ref.target,ref.replace,ref.complement)==
              (evidence.target,evidence.replace,evidence.complement),"clarify")
        a,b = evidence.start,evidence.end
        check(0<=ref.start<ref.end<=len(text),"clarify")
        whole = text[a:b]
        candidate = text[ref.start:ref.end]
        english = bool(re.search(r"\b(?:alone|exclusively|and)\b",text[b:]))
        rule = resolve(result,ref.target,whole,"include",text,english)
        if (ref.start,ref.end)!=(a,b):
            # The shorter citation must be the actual operand, not another
            # occurrence or a prefix of a different region. Retain ambiguity.
            from .scope_atoms import obligations
            atom = obligations(ref.source,text,len(nodes),request.follow)
            check(atom and (ref.start,ref.end)==(atom.start,atom.end)
                  and a<=ref.start<ref.end<=b,"clarify")
            if not rule.get("pending"):
                check(resolve(result,ref.target,candidate,"include",text,english)==rule,"clarify")
        rules.append(rule)
    for node,goal in zip(nodes,goals):
        forecast = sg.applies(node,"forecast")
        check(forecast!=sg.applies(node,"orders"),"clarify")
        check(goal.metric==("gmv_forecast" if forecast else "average_order_value"),"clarify")
        required = {s.source for s in scopes if sg.applies(node,s.target)}
        check(len(goal.depends_on)==len(required) and set(goal.depends_on)==required,"clarify")
    return sg.bind(nodes,rules,follow=request.follow,replace=all(s.replace for s in scopes))


def verify(result,nodes,request,planner,recheck):
    if planner.transport is None:
        plan = expected(request,nodes)
    else:
        try:
            payload = message(request)
        except ValueError:
            raise Stop("clarify") from None
        if planner.journal is None:
            try:
                plan = decode(planner.transport(payload))
            except Exception:
                raise Stop("clarify") from None
        else:
            plan = planner.journal.exchange(request,payload,planner.transport,recheck,
                                            lambda p:bind(result,request,nodes,p))
    bound = bind(result,request,nodes,plan)
    if recheck:
        recheck()
    return bound,dict(policy=request.policy,adapter=plan.version,digest=canonical_plan_sha256(plan))
