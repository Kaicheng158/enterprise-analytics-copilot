"""Resource investigation on top of verified target and group evidence."""
from dataclasses import replace
from fractions import Fraction
from math import ceil

from ..business import compact
from ..core import Stop, need
from ..decision import investigate_groups
from ..reference import ordered
from ..targets import TargetDialogue, stop
from .language import interpret


PROMPTS = {
    "unit": "上限的单位是可直接改变的事件次数，还是需要换算的人力或费用？",
    "bound": "请给出一个非负整数上限，并确认是全部组共享还是每组各有。",
    "direction": "调整方向与目标不符。请确认要增加还是减少当前分子事件。",
    "scope": "无法确认新增条件或分组范围，请明确当前获准分组内的调整条件。",
    "limit": "可调整多少次？额度由全部组共享，还是每组各有？",
    "objective": "要优先让更多组达标，还是比较净收益？前者需要次数上限，后者还需干预效果、成本和单位价值。",
    "conversion": "投入量不能直接当成事件次数。请给出各组每单位投入能改变的事件次数及其依据。",
    "value": "缺少干预效果、增量价值与成本证据，无法核算净收益或断言哪组值得投资。",
}


def clarify(reason):
    if reason not in PROMPTS:
        return stop(reason)
    text = PROMPTS[reason]
    return dict(status="clarify",reason=reason,question=text,lines=[dict(text=text,sources=[])])


def allocate(gaps,bound,limits):
    """Enumerate every maximum-cardinality set. At most eight authorized groups."""
    met = sorted(k for k,v in gaps.items() if not v)
    eligible = sorted(k for k,v in gaps.items() if bound and 0<v<=bound.limit
                      and v<=limits.get(k,v))
    plans = []
    if eligible:
        # Each frontier entry spends only the per-group minimum, never surplus.
        frontier = [((),0)]
        for group in eligible:
            frontier += [(chosen+(group,),used+gaps[group]) for chosen,used in frontier
                         if bound.scope=="each" or used+gaps[group]<=bound.limit]
        best = max(len(selection) for selection,_ in frontier)
        plans = sorted(list(selection) for selection,_ in frontier if len(selection)==best)
    return dict(limit=bound.limit if bound else None,scope=bound.scope if bound else None,
                need=gaps,met=met,eligible=eligible,plans=plans,capacity=limits)


def prompt(issue,bound):
    if issue=="objective" and bound is not None:
        return "在当前上限下，希望优先增加达标组数，还是评估净收益？后者还需要干预效果、成本和单位价值。"
    return PROMPTS[issue]


def describe(scenario,subject,target,label,issue,refs,cap_refs):
    lines = []
    def add(text,proof=()):
        lines.append(dict(text=text,sources=list(proof)))

    higher = target.direction=="higher"
    direction = "增加" if higher else "减少"
    threshold = "至少" if higher else "至多"
    gaps = scenario["need"]
    met = scenario["met"]
    bound = scenario["limit"]
    cap = scenario["capacity"]
    add(f"{subject[:7]}，固定各组分母，{label}比例目标为{threshold} {target.percent}%。"
        f"假设每次调整能{direction}一个分子事件，且各组互不影响。",refs)
    if met:
        add("已达标的组为"+"、".join(met)+"，不占用额度。",refs)
    if len(met)<len(gaps):
        add(f"未达标组至少还需{direction} "+"，".join(f"{k} {v} 次" for k,v in gaps.items() if v)+"。",refs)
    if bound is not None:
        shared = scenario["scope"]=="shared"
        add(("全部组共享" if shared else "每组各有")+f" {bound} 次上限。")
        if cap:
            add("另有调整上限，"+"，".join(f"{k} {v} 次" for k,v in cap.items())+"。",cap_refs)
        plans = scenario["plans"]
        if plans:
            add("单独分配时，算术上可新增达标的组为"+"、".join(scenario["eligible"])+"。",refs+cap_refs)
            options = [" + ".join(f"{k}（{gaps[k]} 次）" for k in plan) for plan in plans]
            count = len(plans[0])
            prefix = f"若以新增达标组数为目标，最多同时新增 {count} 组。"
            if len(plans)>4:
                prefix += f"共 {len(plans)} 种并列组合，以下列出前四种。"
            add(prefix+" 或 ".join(options[:4])+"。",refs+cap_refs)
            if shared and len(plans)==1:
                unused = bound-sum(gaps[k] for k in plans[0])
                add(f"按最低所需次数分配后，共享额度剩余 {unused} 次。",refs+cap_refs)
        elif len(met)<len(gaps):
            add("在这些上限下，没有新的组能达到门槛。",refs+cap_refs)
    if issue:
        add(prompt(issue,bound))
    add("这里只核对数量条件，实际可行性、干预效果和净收益尚未验证。")
    return lines


class ResourceDialogue(TargetDialogue):
    """One authenticated context. Persist no budgets or side effects from a what-if."""

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._bound = None
        self._resource_active = False

    def start(self,question):
        with self._lock:
            saved = self._saved
            prior,self._bound = self._bound,None
            active,self._resource_active = self._resource_active,False
            if not saved:
                return super().start(question)
            self._saved = self._pending = None
            try:
                text = compact(question)
                event = saved.report["measure"]["fields"][0]
                req = interpret(text,self._terms,event,prior,active=active)
                if req is None:
                    self._saved = saved
                    return super().start(question)
                self._guard(saved)
                self._source.splits = dict(saved.splits)
                answer = self._resource(saved,req)
                self._guard(saved)
                self._saved = replace(saved,splits=dict(self._source.splits))
                self._focus,self._decision = "far","done"
                self._resource_active = True
                if answer.get("scenario"):
                    self._bound = req.bound
                return answer
            except Stop as error:
                self._limits = None
                if error.level=="clarify":
                    try:
                        self._guard(saved)
                    except Stop as failed:
                        return dict(status=failed.level,reason=failed.code)
                    self._saved = saved
                    return clarify(error.code)
                return dict(status=error.level,reason=error.code)
            finally:
                self._source.splits = {}

    def _resource(self,saved,req):
        if req.issue and req.issue not in ("limit","objective","conversion","value"):
            return clarify(req.issue)
        fields = tuple(saved.report["measure"]["fields"])
        subject,_ = ordered(saved)
        if fields not in self._catalog.ratios:
            return clarify("metric")
        target = self._target
        if not target or (target.scope!=saved.scope or target.fields!=fields or subject not in target.months):
            return clarify("target")
        if req.movement and req.movement!=target.direction:
            return clarify("direction")
        if saved.policy=="literal" or not self._catalog.segments:
            return clarify("split_scope")
        cards,cells,refs = investigate_groups(self._source,self._catalog,saved,["gap"],target)
        if "gap" not in cards:
            return clarify("group_base")
        gaps = {k:ceil(Fraction(v)) for k,v in cards["gap"]["values"].items()}
        limits,cap_refs = {},[]
        if self._capacity and req.bound and any(0<v<=req.bound.limit for v in gaps.values()):
            checked,cap_refs = self._read_limits(saved,subject,gaps,refs)
            limits = {k:v["limit"] for k,v in checked.items()}
        scenario = allocate(gaps,req.bound,limits)
        label = self._terms[fields[0]][0]+"占"+self._terms[fields[1]][0]+"的"
        lines = describe(scenario,subject,target,label,req.issue,refs,cap_refs)
        result = dict(status="partial" if req.issue else "verified",fields=list(fields),subject=subject,
                      target=[target.direction,target.percent],fixed_base=True,feasible=None,financial=False,
                      lines=lines,scenario=scenario)
        if req.issue:
            result.update(reason=req.issue)
            if req.issue!="value":
                result.update(question=prompt(req.issue,req.bound))
        return result
