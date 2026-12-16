"""Follow-up target analysis within one live, authenticated investigation."""
from dataclasses import dataclass, replace
from fractions import Fraction
from math import ceil

from ..answer import percent
from ..business import compact
from ..core import Stop, need
from ..decision import DecisionDialogue, Target, investigate_groups
from ..investigation import Investigation
from ..reference import ordered
from .language import parse


@dataclass(frozen=True)
class Capacity:
    """Server-approved upper bound on adjustable events in the target direction."""

    target: Target
    field: str


MESSAGES = {
    "scope": "有分组、条件或限定词无法确认。要按当前获准的全部分组核对吗？",
    "unit": "是看比例相差几个百分点，还是固定分母后至少需要改变几次？",
    "direction": "请确认要找缺口最大还是最小，调整方向需与已核准目标一致。",
    "target": "这个月份尚无适用目标。请确认核准的目标比例、方向和适用范围。",
    "metric": "请先确认达标所用的比例和统计群体。",
    "cancel": "已停止这项核查。",
    "group_base": "有组在目标月分母为零，无法完整排名。请核对分组覆盖。",
    "split_scope": "当前不能读取分组，请先确认分组权限。",
    "missing_context": "请先选择要核对的比例与比较月份。",
    "insufficient": "缺少干预效果、单位增量价值和完整成本，无法核算净收益或比较回报。",
}


def stop(reason):
    message = MESSAGES.get(reason,"请核对可用的分组证据。")
    status = "stop" if reason in ("insufficient","cancel") else "clarify"
    answer = dict(status=status,reason=reason,lines=[dict(text=message,sources=[])],
                  financial=False,feasible=None,panels={})
    if status=="clarify":
        answer["question"] = message
    return answer


def panel(values,order):
    ranking = [v for v in values.values() if v>0]
    top = (max if order=="far" else min)(ranking) if ranking else None
    return dict(values={k:str(v) if isinstance(v,Fraction) else v for k,v in values.items()},
                leaders=sorted(k for k,v in values.items() if v==top))


def render(result,cells,refs,cap_refs):
    date = result["subject"][:7]
    direction,rate = result["target"]
    boundary,action = ("至少","增加") if direction=="higher" else ("至多","减少")
    lines = []
    def add(text,sources=()):
        lines.append(dict(text=text,sources=list(sources)))

    add(f"{date} 目标为{boundary} {rate}%，固定各组分母，只比较尚未达标的组。",refs)
    leaders = []
    for name,data in result["panels"].items():
        is_rate = name=="pp"
        title = "距目标的百分点差" if is_rate else f"达标至少需{action}的次数（向上取整）"
        extremes = "最大" if result["order"]=="far" else "最小"
        best = data["leaders"]
        leaders.append(best)
        ranking = extremes+"的是"+"、".join(best) if best else "各组均已达标"
        detail = "，".join(k+" "+(percent(Fraction(v)/100,"个百分点") if is_rate else str(v)+" 次")
                         for k,v in data["values"].items())
        add(title+"，"+ranking+"。"+detail+"。",refs)
    if len(leaders)==2 and leaders[0]!=leaders[1]:
        add("两种口径的首位不同，次数还受分母规模和整数门槛影响。",refs)
    add("当月分子/分母为"+"，".join(f"{k} {x}/{d}" for k,(x,d,_,_) in cells.items())+"。",refs)
    if result["capacity"]:
        detail = "，".join(f"{k} 上限 {v['limit']} 次，仍缺 {v['short']} 次"
                         for k,v in result["capacity"].items())
        add("即使可调整次数用满，按整数门槛计算，"+detail+"。",refs+cap_refs)
    if "ease" in result["missing"]:
        add("缺口大小不能说明哪组最容易达标。还需核实可调整资源、干预效果和执行限制。")
    if "value" in result["missing"]:
        if cap_refs and not result["capacity"]:
            add("此前核实的可调整次数上限只约束数量，不能替代成本或收益证据。",cap_refs)
        add(MESSAGES["insufficient"])
    return dict(result,lines=lines)


class TargetDialogue(DecisionDialogue):
    def __init__(self,*args,capacity=None,**kwargs):
        super().__init__(*args,**kwargs)
        self._focus = None
        self._limits = None
        if capacity is not None:
            need(type(capacity) is Capacity and self._target is not None and
                 capacity.target==self._target and capacity.field not in self._target.fields and
                 dict(self._catalog.units).get(capacity.field) in ("count","number") and
                 all(capacity.field not in pair for pair in self._catalog.ratios),"capacity_policy")
        self._capacity = capacity

    def start(self,question):
        with self._lock:
            try:
                req = parse(compact(question),self._focus is not None)
            except Stop:
                req = None
            prior,self._focus = self._focus,None
            if req is None:
                self._limits = None
                result = super().start(question)
                if result.get("goal")=="gap" and result.get("status")=="verified":
                    self._focus = "far"
                return result
            saved,self._saved = self._saved,None
            self._pending = self._decision = None
            if not saved:
                self._limits = None
                return stop("missing_context")
            try:
                self._guard(saved)
                self._source.splits = dict(saved.splits)
                order = req.order or ("near" if req.ease else prior or "far")
                answer = self._answer(saved,req,order)
                self._guard(saved)
                self._saved = replace(saved,splits=dict(self._source.splits))
                self._focus = order if answer.get("panels") else prior or "far"
                self._decision = "done"
                return answer
            except Stop as error:
                self._limits = None
                if error.level=="clarify":
                    try:
                        self._guard(saved)
                    except Stop as failure:
                        return dict(status=failure.level,reason=failure.code)
                    self._saved = saved
                    return stop(error.code)
                return dict(status=error.level,reason=error.code)
            finally:
                self._source.splits = {}

    def _answer(self,saved,req,order):
        if req.issue:
            return stop(req.issue)
        if not req.units:
            return stop("insufficient")
        subject,_ = ordered(saved)
        fields = tuple(saved.report["measure"]["fields"])
        if fields not in self._catalog.ratios:
            return stop("metric")
        target = self._target
        if not target or target.scope!=saved.scope or target.fields!=fields or subject not in target.months:
            return stop("target")
        if req.movement and req.movement!=target.direction:
            return stop("direction")
        if not self._catalog.segments or saved.policy=="literal":
            return stop("split_scope")
        cards,cells,refs = investigate_groups(self._source,self._catalog,saved,["gap"],target)
        if "gap" not in cards:
            return stop("group_base")
        # v6 reports exact event equivalents. Do not rank rounded percentages.
        exact = {k:Fraction(v) for k,v in cards["gap"]["values"].items()}
        events = {k:ceil(v) for k,v in exact.items()}
        points = {k:v*100/cells[k][1] for k,v in exact.items()}
        panels = {u:panel(values,order) for u,values in (("pp",points),("events",events)) if u in req.units}
        capacity,cap_refs = {},[]
        if req.ease and self._capacity and any(events.values()):
            capacity,cap_refs = self._read_limits(saved,subject,events,refs)
        elif req.value and self._limits is not None:
            cap_refs = self._limits[1]
        missing = [k for k,flag in (("ease",req.ease),("value",req.value)) if flag]
        result = dict(status="partial" if missing else "verified",subject=subject,fields=list(fields),
                      order=order,target=[target.direction,target.percent],panels=panels,
                      capacity=capacity,missing=missing,feasible=None,financial=False)
        return render(result,cells,refs,cap_refs)

    def _read_limits(self,saved,subject,events,refs):
        if self._limits is None:
            check = Investigation(self._source,self._catalog,saved.report["periods"],saved.scope)
            check.receipts.update(refs)
            field = self._capacity.field
            _,total_ref = check.read(field)
            groups,group_ref = check.read(field,True)
            need(set(groups)==set(events),"capacity_alignment")
            check.guard()
            self._limits = groups,[total_ref,group_ref]
        groups,proof = self._limits
        index = saved.report["periods"].index(subject)
        caps = {k:int(groups[k][index]) for k in sorted(groups)}
        return {k:dict(limit=v,short=max(events[k]-v,0)) for k,v in caps.items()},list(proof)
