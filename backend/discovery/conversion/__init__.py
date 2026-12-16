"""Approved efficiency evidence and counterfactual effort plans in a guarded session."""
from dataclasses import dataclass,replace
from fractions import Fraction as F
from math import ceil

from ..business import compact
from ..core import Stop,need
from ..decision import Target,investigate_groups
from ..investigation import Investigation
from ..reference import ordered
from ..intent import normalize
from ..resources import ResourceDialogue,clarify
from .plan import Plan,parse,solve


@dataclass(frozen=True)
class Effort:
    """Approved additive minutes and adjusted-event counts, never an unweighted rate."""

    target: Target
    minutes: str
    events: str


QUESTIONS = {
    "ambiguous_limit":"请确认要更正的是共享上限还是逐组上限。",
    "rate":"每次耗时或每小时可调整次数必须大于零。请确认换算值。",
    "conversion":"已保留工时上限。每次调整要多少分钟，或每小时能做几次？",
    "conflict":"核准效率与用户假设不一致。要按核准数据算，还是只按假设算？",
    "incomplete":"部分组没有有效的核准换算数据，请补充相应组的总分钟和调整次数。",
    "time_budget":"可用工时是多少？请说明是全部组共享还是每组各有。",
    "conversion_scope":"请确认调整单位、工时上限和适用分组。未确认的条件不会自动移除。",
    "selection":"缺少所选来源，请确认要采用的换算依据。",
    "duplicate":"同一维度出现多个上限或换算值。请确认要保留的值。",
    "event_budget":"次数上限只能是非负整数，请核对单位。",
}
LABELS = {"pool_minutes":"共享分钟","group_minutes":"每组分钟",
          "pool_count":"共享次数","group_count":"每组次数"}
SOURCES = {"approved":"核准数据","assumption":"用户假设"}


def display(result,refs,proof,raw):
    allocation = result["allocation"]
    gaps = allocation["need"]
    lines = []
    def add(text,sources=()):
        lines.append(dict(text=text,sources=list(sources)))

    side,t = result["target"]
    op,verb = ("至少","增加") if side=="higher" else ("至多","减少")
    add(f"{result['subject'][:7]} {result['label']}，固定各组分母，目标为{op} {t}%。分子至少需{verb}的次数向上取整。",refs)
    add("，".join(f"{k} 差 {d} 次" if d else f"{k} 已达标" for k,d in gaps.items())+"。",refs)
    if allocation["limits"]:
        add("，".join(f"{LABELS[k]} {v}" for k,v in allocation["limits"].items())+"。")
    if allocation["capacity"]:
        add("另有核准调整上限，"+"，".join(f"{k} {v} 次" for k,v in allocation["capacity"].items())+"。",refs)
    if raw and not allocation["variants"]:
        add("已核对分组作业记录，给出工时上限后可核算组合。",proof)
    selected = allocation["selected"]
    for origin,branch in allocation["variants"].items():
        evidence = refs+proof if origin=="approved" else refs
        heading = SOURCES[origin]
        if selected:
            heading += "（本轮采用）" if selected==origin else "（仅供对照）"
        if origin=="approved":
            detail = "，".join(f"{g} {m} 分钟 / {n} 次" if m and n else f"{g} 缺有效记录"
                              for g,(m,n) in raw.items())
        else:
            detail = f"各组统一按 {next(iter(branch['minutes'].values()))} 分钟/次"
        add(heading+"，"+detail+"。",proof if origin=="approved" else ())
        if branch["unknown"]:
            add("、".join(branch["unknown"])+" 的工时未知，只比较证据齐全的组，无法判定全局最优。",evidence)
        plans = branch["plans"]
        if not plans:
            add("已知条件下没有可新增达标的组。" if not branch["unknown"]
                else "已知子集中没有新增达标方案。",evidence)
            continue
        summary = f"按新增达标组数比较，最多同时新增 {len(plans[0]['groups'])} 组。"
        if len(plans)>4:
            summary += f"共 {len(plans)} 个并列方案，以下列前四个。"
        def option(plan):
            parts = [f"{g} {gaps[g]} 次 × {branch['minutes'][g]} 分钟" for g in plan["groups"]]
            remaining = "" if plan["left"] is None else f"，共享余额 {plan['left']} 分钟"
            return " + ".join(parts)+f"，用时 {plan['used']} 分钟"+remaining
        add(summary+" 或 ".join(map(option,plans[:4]))+"。",evidence)
    if result.get("question"):
        add(result["question"])
    add("假定单位耗时恒定、各组互不影响，未验证实际可行性、效果或净收益。")
    return lines


class ConversionDialogue(ResourceDialogue):
    def __init__(self,*args,effort=None,**kwargs):
        super().__init__(*args,**kwargs)
        if effort is not None:
            need(type(effort) is Effort and self._target is not None
                 and effort.target==self._target,"effort_policy")
            fields = {effort.minutes,effort.events}
            need(len(fields)==2 and all(dict(self._catalog.units).get(k) in ("count","number")
                 for k in fields) and not any(fields.intersection(pair) for pair in self._catalog.ratios)
                 and (not self._capacity or self._capacity.field not in fields),"effort_policy")
        self._effort = effort
        self._plan = self._proof = None

    def start(self,question):
        with self._lock:
            saved = self._saved
            if not saved:
                self._plan = self._proof = None
                return super().start(question)
            try:
                event = saved.report["measure"]["fields"][0]
                plan = parse(compact(question),self._plan,aliases=map(normalize,self._terms[event]))
                if plan is None:
                    self._plan = self._proof = None
                    return super().start(question)
                self._guard(saved)
                if self._bound and not self._plan:
                    dimension = "pool_count" if self._bound.scope=="shared" else "group_count"
                    if getattr(plan,dimension) is None:
                        plan = replace(plan,**{dimension:self._bound.limit})
                self._pending = self._bound = None
                self._source.splits = dict(saved.splits)
                answer = self._convert(saved,plan)
                self._guard(saved)
                self._saved = replace(saved,splits=dict(self._source.splits))
                self._plan = plan
                self._decision = "done"
                return answer
            except Stop as error:
                self._proof = None
                if error.level=="clarify":
                    try:
                        self._guard(saved)
                    except Stop as guard_error:
                        error = guard_error
                    else:
                        if error.code not in QUESTIONS:
                            return clarify(error.code)
                        return dict(status="clarify",reason=error.code,question=QUESTIONS[error.code])
                self._saved = self._plan = self._limits = self._bound = None
                return dict(status=error.level,reason=error.code)
            finally:
                self._source.splits = {}

    def _approved(self,saved,gaps,refs,subject):
        if self._proof is None:
            check = Investigation(self._source,self._catalog,saved.report["periods"],saved.scope)
            check.receipts.update(refs)
            index = saved.report["periods"].index(subject)
            values,proof = [],[]
            for field in (self._effort.minutes,self._effort.events):
                _,total = check.read(field)
                groups,split = check.read(field,True)
                need(set(groups)==set(gaps),"effort_alignment")
                values.append({g:int(pair[index]) for g,pair in groups.items()})
                proof.extend([total,split])
            check.guard()
            self._proof = {g:(values[0][g],values[1][g]) for g in gaps},proof
        return self._proof

    def _convert(self,saved,plan):
        fields = tuple(saved.report["measure"]["fields"])
        target = self._target
        subject,_ = ordered(saved)
        need(fields in self._catalog.ratios,"metric","clarify")
        need(target and target.scope==saved.scope and target.fields==fields
             and subject in target.months,"target","clarify")
        need(saved.policy!="literal" and self._catalog.segments,"split_scope","clarify")
        cards,_,refs = investigate_groups(self._source,self._catalog,saved,["gap"],target)
        need("gap" in cards,"group_base","clarify")
        gaps = {k:ceil(F(v)) for k,v in cards["gap"]["values"].items()}
        rates,raw,proof,limits = {},{},[],{}
        if self._effort and any(gaps.values()):
            raw,proof = self._approved(saved,gaps,refs,subject)
            rates["approved"] = {g:F(m,n) if m and n else None for g,(m,n) in raw.items()}
        if plan.assumption is not None:
            rates["assumption"] = dict.fromkeys(gaps,plan.assumption)
        need(not plan.selected or plan.selected in rates,"selection","clarify")
        has_time = plan.pool_minutes is not None or plan.group_minutes is not None
        if has_time and rates and self._capacity and any(gaps.values()):
            checked,cap_refs = self._read_limits(saved,subject,gaps,refs+proof)
            need(not set(cap_refs).intersection(refs+proof),"receipt")
            limits = {k:v["limit"] for k,v in checked.items()}
            refs = refs+cap_refs
        variants = {source:solve(plan,gaps,limits,entries) for source,entries in rates.items()} if has_time else {}
        issue = None
        if not has_time:
            issue = "time_budget"
        elif not rates and any(gaps.values()):
            issue = "conversion"
        elif not plan.selected and len(rates)>1 and any(
                d and rates["approved"][g] not in (None,plan.assumption) for g,d in gaps.items()):
            issue = "conflict"
        elif any(v["unknown"] for k,v in variants.items() if not plan.selected or k==plan.selected):
            issue = "incomplete"
        allocation = dict(limits=plan.limits(),selected=plan.selected,need=gaps,capacity=limits,variants=variants)
        label = self._terms[fields[0]][0]+"占"+self._terms[fields[1]][0]+"的比例"
        result = dict(label=label,status="partial" if issue else "verified",allocation=allocation,fields=list(fields),
                      target=[target.direction,target.percent],subject=subject,financial=False,feasible=None)
        if issue:
            result.update(reason=issue,question=QUESTIONS[issue])
        if not variants:
            result["scenario"] = dict(need=gaps,plans=[])
        result["lines"] = display(result,refs,proof,raw)
        return result
