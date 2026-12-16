"""Conditionally stress a private, authenticated proposal without applying edits."""
from copy import deepcopy
from fractions import Fraction as F

from ..business import compact
from ..conversion import SOURCES
from ..core import Stop,need
from ..proposal import ProposalDialogue
from .language import parse,related
from .tools import inspect

PROMPT = {
    "sensitivity_context":"请先核验一个有共享和逐组工时上限的候选，再测试它的稳健性。",
    "sensitivity_axis":"变化的是完成任务所需的用时、共享工时上限，还是每组工时上限？",
    "sensitivity_group":"请指定当前范围内的一组，或说明各组用时统一变化。",
    "sensitivity_direction":"请说明增加、减少，或给出上下浮动范围。",
    "sensitivity_amount":"请给出变化百分比，或询问可承受的临界值。",
    "sensitivity_source":"请先选定核准数据或用户假设，并在该来源下核验候选。",
    "sensitivity_evidence":"缺少有效的组内用时证据，请补齐后重新核验候选。",
    "sensitivity_probability":"缺少偏差分布和实际结果，无法计算成功概率。可给出用时变化百分比来测试条件。",
}
LABEL = {"pool_minutes":"共享上限","group_minutes":"每组上限"}


def fmt(value):
    number = F(value)
    for digits in range(5):
        scaled = number*10**digits
        if scaled.denominator==1:
            raw = str(abs(scaled.numerator)).zfill(digits+1)
            return ("-" if number<0 else "")+(raw[:-digits]+"."+raw[-digits:] if digits else raw)
    return str(number)


def display_percent(value):
    exact = fmt(value)
    if "/" in exact:
        approx = fmt(F(round(F(value)*100),100))
        return f"约 {approx}%（精确值 ({exact})%）"
    return exact+"%"


def render(original,trial,steps,work):
    refs = sorted({s for line in original["lines"] for s in line["sources"]})
    lines = []
    def add(text):
        lines.append(dict(text=text,sources=list(refs)))
    rows = trial["rows"]
    old = sum(r["before"] for r in rows)
    retained = sum(r["after"] and r["before"] for r in rows)
    gained = sum(not r["before"] for r in rows)
    demand = trial["axis"]=="demand"
    direction = "≤" if demand else "≥"
    target = (trial.get("group","各组")+"用时") if demand else LABEL[trial["axis"]]
    pct = F(trial["percent"])
    delta = ("+" if pct>0 else "")+fmt(pct)+"%"
    mode = "按各项可同时到达不利端点的最坏情景，" if trial["interval"] else ""
    pool,local = map(fmt,trial["tested"])
    add(f"{mode}{target} {delta}，原 {old} 种组合中 {retained} 种仍达标，新增 {gained} 种。")
    add(f"{SOURCES[trial['source']]}，固定分母，目标新增达标 {trial['goal']} 组。"
        f"共享 {pool}、每组 {local} 分钟，其余条件不变。")
    if original["proposal"].get("restricted"):
        add("仅核验原候选指定的分组。")
    if trial["pinned"]:
        add("保持锁定 "+"、".join(trial["pinned"])+"。")
    if demand and not trial.get("group") and old:
        best = max(F(r["threshold"]) for r in rows if r["before"])
        leaders = [r for r in rows if F(r["threshold"])==best and r["before"]]
        names = "、".join(" + ".join(r["groups"]) for r in leaders[:3])
        if len(leaders)>3:
            names += f" 等 {len(leaders)} 种组合"
        add(f"若各组用时同比例增加，{names} 可承受的增幅最大，为{display_percent(best)}。超过该值，原组合全部失效。")
    if rows:
        add(f"下列用时为合计 / 单组最高（分钟）。{target}相对原案的变化率 {direction} 临界值时达标，取等有效。")
    for row in sorted(rows,key=lambda r:not r["after"]):
        label = "新增" if not row["before"] else "仍可" if row["after"] else "超出"+"和".join(LABEL[k] for k in row["violations"])
        boundary = "该组变化无影响"
        if row["threshold"] is not None:
            boundary = f"临界 {display_percent(row['threshold'])}，瓶颈为"+"、".join(LABEL[k] for k in row["bottleneck"])
        add(" + ".join(row["groups"])+"，"+label+"，"+" / ".join(map(fmt,row["usage"]))+"，"+boundary+"。")
    if not rows:
        add("原案和该情景均无满足目标的组合。")
    add("仅作情景核算，未改原案，不能由此推断成功概率。")
    return dict(status="verified",sensitivity=trial,steps=steps,work=work,applied=False,financial=False,
                feasible=None,probability=None,lines=lines,subject=original["subject"],
                fields=list(original["fields"]),target=list(original["target"]))


RESTORE = ("再核验原候选","回到原案","查看原候选","恢复原案")


class SensitivityDialogue(ProposalDialogue):
    def __init__(self,*args,full_scan=False,**kwargs):
        super().__init__(*args,**kwargs)
        self._original = self._stress = None
        self._full_scan = full_scan

    def _discard(self):
        self._original = self._stress = None
        super()._discard()

    def _trial(self,text):
        if self._saved:
            self._guard(self._saved)
        if self._basis:
            branches = self._basis["branches"]
            need(len(branches)==1,"sensitivity_source","clarify")
            need("unknown" not in next(iter(branches.values())),"sensitivity_evidence","clarify")
        need(self._saved and self._basis and self._active and self._original and self._previous,
             "sensitivity_context","clarify")
        if text in RESTORE:
            answer = deepcopy(self._original)
            self._guard(self._saved)
            self._stress = None
            return answer
        stress = parse(text,self._stress)
        trial,steps,work = inspect(stress,self._forward["allocation"],self._original["proposal"],
                                  fixed=self._full_scan)
        answer = render(self._original,trial,steps,work)
        self._guard(self._saved)
        self._stress = stress
        return answer

    def start(self,question):
        with self._lock:
            try:
                text = compact(question)
                if (text in RESTORE or
                        (self._basis or self._original) and related(text,self._stress)):
                    return self._trial(text)
                self._original = self._stress = None
                answer = super().start(question)
                if answer.get("proposal"):
                    self._original = deepcopy(answer)
                return answer
            except Stop as error:
                self._stress = None
                if error.level=="clarify":
                    try:
                        if self._saved:
                            self._guard(self._saved)
                    except Stop as changed:
                        error = changed
                    else:
                        return dict(status="clarify",reason=error.code,
                                    question=PROMPT.get(error.code,PROMPT["sensitivity_axis"]))
                self._discard()
                return dict(status=error.level,reason=error.code)
