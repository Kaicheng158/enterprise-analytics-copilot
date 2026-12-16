"""Parse candidate coordinates separately from edits to the original budget."""
from fractions import Fraction as F
import re

from ..conversion.plan import NUM,quantity
from ..core import need
from .tools import Candidate


POOL = r"共享|共用|总共|总"
LOCAL = r"每组|单组|各组|逐组"
MIX = re.compile(r"拼|合用|合在一起|放在一起|合并|各取|组合起来|搭配|最小值|最小的?增量|分别取")
ANCHOR = re.compile(r"刚才|上一(?:个|轮)|在此基础|再加|再增|再补|再多")
FIELD = re.compile(rf"(?P<scope>{POOL}|{LOCAL})(?:工时|时间|次数|额度|预算)?(?:上限)?(?:只(?=加|补|增加))?"
                   rf"(?P<op>再增加|再加|再多|再补|增加到|提高到|维持|改为|改成|加到|调整为|为|是|增加|加|补|多|\+)?"
                   rf"(?P<value>{NUM})(?P<unit>分钟|小时|次)?")
FILL = re.compile(r"能不能|可不可以|是否|可行|可以|能否|请问|请|帮我|如果|假如|假设|那么|那|这样做|这样|还|我们|"
                  r"方案|两个|两种|两项|两边|各自|各取|分别取|分别|最小值|最小|最低|小的|上限|增量|值|"
                  r"合在一起|放在一起|组合起来|拼起来|拼在一起|合并|合用|拼|搭配|一起|起来|在此基础上|刚才|上一轮|上一个|"
                  r"基础上|候选|核验|验证|测算|算算|检查|够用|达标|达到目标|满足目标|同时|这|把|取|里|的|"
                  r"都|用|按|在|两|个|和|与|及|能|可|行|吗|呢|够|有|了|就|再|[,;、?。]")
GROUPS = re.compile(r"(?:只选|只看|限定)(g_[a-z0-9_]+(?:(?:和|、|\+)g_[a-z0-9_]+)*)")


def intent(text,active,previous):
    if MIX.search(text):
        return True
    if not active:
        return False
    if re.search(r"核验|验证|候选|只选|只看|限定",text):
        return True
    if re.fullmatch(rf"(?:{POOL}|{LOCAL})(?:工时|次数)?(?:上限)?(?:改为|改成|调整为){NUM}(?:分钟|小时|次)",text):
        return False
    if re.search(r"加|补|\+|增加|上限",text) and re.search(NUM,text):
        return True
    return bool(FIELD.search(text) or ANCHOR.search(text) or previous and text in ("为什么","为什么呢","怎么核算"))


def bind(text,request,frontier,previous):
    need(len(frontier["branches"])==1,"candidate_source","clarify")
    source,branch = next(iter(frontier["branches"].items()))
    need("unknown" not in branch,"candidate_evidence","clarify")
    need(len(branch["cases"])==1,"candidate_lock","clarify")
    case = branch["cases"][0]
    need(not re.search(r"核准|假设(?:的|数据|效率|口径)",text),"candidate_source","clarify")
    if text in ("为什么","为什么呢","怎么核算"):
        need(previous,"candidate_context","clarify")
        return source,branch["goal"],case["pinned"],previous
    groups = ()
    if match:=GROUPS.search(text):
        groups = tuple(re.split(r"和|、|\+",match[1]))
        text = text[:match.start()]+text[match.end():]
    base = tuple(F(frontier["limits"][k]) for k in request.axes)
    anchored = bool(ANCHOR.search(text))
    if anchored:
        need(previous,"candidate_context","clarify")
        if not groups:
            groups = previous.groups
    coords = {}
    def consume(match):
        key = 0 if re.fullmatch(POOL,match["scope"]) else 1
        need(key not in coords,"candidate_scope","clarify")
        unit = match["unit"]
        if unit:
            need((unit=="次")==(request.unit=="count"),"candidate_scope","clarify")
        value = quantity(match["value"])*(60 if unit=="小时" else 1)
        op = match["op"]
        if op in ("增加","加","补","多","+","再加","再多","再补","再增加"):
            value += (previous.totals if anchored else base)[key]
        coords[key] = value
        return ","
    rest = FIELD.sub(consume,text)
    need(not FILL.sub("",rest),"candidate_scope","clarify")
    if MIX.search(text):
        need(not coords and not anchored and "最" in text,"candidate_scope","clarify")
        need(case["points"],"candidate_missing","clarify")
        totals = tuple(base[i]+min(F(p["add"][i]) for p in case["points"]) for i in (0,1))
    else:
        need(len(coords)==2 or (anchored and coords),"candidate_scope","clarify")
        totals = tuple(coords[i] if i in coords else previous.totals[i] for i in (0,1))
    return source,branch["goal"],case["pinned"],Candidate(totals,groups)
