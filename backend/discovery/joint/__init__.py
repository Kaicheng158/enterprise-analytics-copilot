"""Guard joint scenario projections and render multiple views of one proof."""
from copy import deepcopy
from fractions import Fraction as F

from ..business import compact
from ..conversion import SOURCES
from ..core import Stop,need
from ..sensitivity import SensitivityDialogue,PROMPT,fmt,display_percent
from .language import related,parse
from .tools import investigate,FIELDS,Scenario

ASK = dict(PROMPT,
    joint_scope="请分别写明各组用时、共享工时或每组上限的增减方向及百分比。未指定的上限不会自动调整。",
    joint_conflict="同一项出现多个变化值。请明确最终变化率，已保留上次有效情景。",
    joint_reference="请先确认要更正的情景，各项百分比都相对原候选计算。",
    joint_amount="减少幅度不能超过 100%。")
LABEL = dict(demand="用时",pool_minutes="共享上限",group_minutes="每组上限")


def describe(keys):
    return "和".join(LABEL[k] for k in keys)


def percent(value,view):
    value = F(value)
    if view!="detail" and "/" in fmt(value):
        return "约 "+fmt(F(round(value*100),100))+"%"
    return display_percent(value)


def explain(row):
    if not row["flips"]:
        return ""
    sets = ["与".join(LABEL[k] for k in cause) for cause in row["flips"]]
    return "。从原案只改"+"或只改".join(sets)+"即可翻转"


def render(original,result,view,steps,work):
    refs = sorted({s for line in original["lines"] for s in line["sources"]})
    lines = []
    def add(text):
        lines.append(dict(text=text,sources=list(refs)))

    rows = result["rows"]
    winners = [r for r in rows if r["groups"] in result["leaders"]]
    pool,local = map(fmt,result["tested"])
    old = sum(r["before"] for r in rows)
    kept = sum(r["before"] and r["after"] for r in rows)
    gained = len(rows)-old
    if winners:
        names = "、".join(" + ".join(r["groups"]) for r in winners)
        first = winners[0]
        margin = first["headroom"]
        title = "并列最稳" if len(winners)>1 else "最稳"
        if margin is None:
            add(f"{names} {title}。情景用时为零，按比例增加没有有限临界值。")
        else:
            add(f"{names} {title}。固定情景上限，用时还能统一增加{percent(margin,view)}，取等可行。")
            total,peak = map(fmt,first["usage"])
            prefix = "以第一个组合为例，" if len(winners)>1 else ""
            add(f"{prefix}取 {pool}÷{total} 与 {local}÷{peak} 的较小值减 1，受{describe(first['binding'])}限制。")
    else:
        add("当前情景无解，没有可选的最稳组合。")
        if rows:
            add("原组合超出"+"或".join(LABEL[k] for k in FIELDS[1:] if any(k in r["violations"] for r in rows))+"限制。")
    changes = [f"{LABEL[k]}{'+' if F(x)>0 else ''}{fmt(x)}%" for k,x in zip(FIELDS,result["delta"]) if F(x)]
    base = "、".join(changes) if changes else "无偏差"
    add(f"{SOURCES[result['source']]}，固定分母，相对原案{base}。")
    if original["proposal"].get("restricted"):
        add("仅比较指定组合。")
    if result["pinned"]:
        add("锁定 "+"、".join(result["pinned"])+"。")
    if view!="brief":
        add(f"目标新增达标 {result['goal']} 组。原 {old} 种组合保留 {kept} 种，新增 {gained} 种。")
        if view=="summary":
            changed = next((r for r in rows if any(len(c)>1 for c in r["flips"])),None)
            changed = changed or next((r for r in rows if r["flips"]),None)
            if changed:
                state = "新增达标" if changed["after"] else "超出"+describe(changed["violations"])
                add(" + ".join(changed["groups"])+" "+state+explain(changed)+"。")
            add("可展开复核所有组合。")
        else:
            a,b = map(fmt,result["candidate"])
            d,p,l = [fmt(1+F(v)/100) for v in result["delta"]]
            add(f"共享 {a}×{p}={pool}，每组 {b}×{l}={local} 分钟。用时按原值×{d}，下列为合计 / 峰值（分钟）。")
            for r in rows:
                state = "新增" if not r["before"] else "保留" if r["after"] else "超出"+describe(r["violations"])
                margin = "无有限界" if r["headroom"] is None else display_percent(r["headroom"])
                add(" + ".join(r["groups"])+" "+state+"，"+" / ".join(map(fmt,r["usage"]))+
                    "，用时余量 "+margin+"，瓶颈 "+(describe(r["binding"]) or "无")+explain(r)+"。")
        add("情景核算未修改原案，不代表成功概率。")
    return dict(status="verified",joint=deepcopy(result),view=view,steps=steps,work=work,applied=False,
                financial=False,feasible=None,probability=None,lines=lines,subject=original["subject"],
                fields=list(original["fields"]),target=list(original["target"]))


class JointDialogue(SensitivityDialogue):
    def __init__(self,*args,full_joint=False,**kwargs):
        super().__init__(*args,**kwargs)
        self._cache_joint = None
        self._full_joint = full_joint

    def _discard(self):
        self._cache_joint = None
        super()._discard()

    def _project(self,text):
        if self._saved:
            self._guard(self._saved)
        if self._basis:
            branches = self._basis["branches"]
            need(len(branches)==1,"sensitivity_source","clarify")
            need("unknown" not in next(iter(branches.values())),"sensitivity_evidence","clarify")
        need(self._original and self._saved and self._active and self._previous and self._basis,
             "sensitivity_context","clarify")
        prior = self._cache_joint[1] if self._cache_joint else None
        if not prior and self._stress:
            need(not self._stress.group and not self._stress.interval,"joint_reference","clarify")
            prior = Scenario(**{self._stress.axis:self._stress.percent})
        scenario,view = parse(text,prior)
        proof = self._original["proposal"]
        result,steps,work = investigate(self._forward["allocation"],proof,scenario,
                                       full=self._full_joint,cached=self._cache_joint)
        answer = render(self._original,result,view,steps,work)
        self._guard(self._saved)
        self._cache_joint = (proof,scenario,result)
        self._stress = None
        return answer

    def start(self,question):
        with self._lock:
            try:
                text = compact(question)
                if self._basis and related(text,self._cache_joint):
                    return self._project(text)
                self._cache_joint = None
                return super().start(question)
            except Stop as error:
                if error.level=="clarify":
                    try:
                        if self._saved:
                            self._guard(self._saved)
                    except Stop as changed:
                        error = changed
                    else:
                        return dict(status="clarify",reason=error.code,
                                    question=ASK.get(error.code,ASK["joint_scope"]))
                self._discard()
                return dict(status=error.level,reason=error.code)
