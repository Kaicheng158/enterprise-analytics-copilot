"""Inverse questions are read-only views of the last authenticated plan."""
from copy import deepcopy
from fractions import Fraction as F

from ..business import compact
from ..conversion import ConversionDialogue,SOURCES
from ..core import Stop,need
from .language import parse
from .solver import compare,solve


LABEL = dict(pool_minutes="共享工时",group_minutes="每组工时上限",
             pool_count="共享次数",group_count="每组次数上限",
             capacity="核准调整容量",groups="未达标的候选组数")
ASK = {
    "missing_plan":"请先给出目标比例和工时约束，再反推增量。",
    "time_budget":"缺少工时上限，请先给出共享或逐组上限。",
    "missing_effort":"还缺换算依据，请给出每次调整耗时或每小时可完成次数。",
    "inverse_scope":"请确认要增加的资源、目标组数和需要保留的方案。",
    "dimension":"请指定一个已设置的上限，例如共享工时或每组次数。其余限制保持不变。",
    "retention":"要保留哪个原方案，还是允许重新分配？",
    "option":"请指定当前来源下存在的原方案编号。",
    "actual":"实际已用资源没有记录。请确认已投入量和锁定组，或指定要保留的原方案。",
    "goal_size":"希望在当前最优基础上再多几组，还是指定新增达标组数？",
}


def explain(result,inverse,details,forward,refs,whole):
    allocation = forward["allocation"]
    lines = result["lines"]
    def add(text):
        lines.append(dict(text=text,sources=list(refs)))

    dimension = inverse["resource"]
    label = LABEL[dimension]
    unit = "分钟" if dimension.endswith("minutes") else "次"
    keep = inverse["keep"]
    locked = "逐个保留原方案的最低分配" if keep else "允许重新分配"
    direction,percent = forward["target"]
    threshold = "至少" if direction=="higher" else "至多"
    fixed = [f"{LABEL[k]} {v} {'分钟' if k.endswith('minutes') else '次'}"
             for k,v in sorted(inverse["limits"].items()) if k!=dimension]
    suffix = "，保持"+"、".join(fixed)+"不变" if fixed else ""
    add(f"{forward['subject'][:7]} {forward['label']}{threshold} {percent}%，固定分母，{locked}。"
        f"仅测算{label}的增量{suffix}。")
    for origin,entry in inverse["branches"].items():
        heading = SOURCES[origin]
        if "unknown" in entry:
            add(heading+"中"+"、".join(entry["unknown"])+"缺少有效工时，无法证明最低增量或无解。")
            continue
        rates = allocation["variants"][origin]["minutes"]
        base = F(inverse["limits"][dimension])
        add(f"{heading}下，当前最多新增达标 {entry['current']} 组，目标为 {entry['goal']} 组。")
        work = details[origin]
        if len(work)>4:
            add(f"原方案共 {len(work)} 种，以下展示前四种，完整对照见结构化结果。")
        for row,candidates,blocked in work[:4]:
            prefix = ("保留 "+"、".join(row["pinned"])+"。") if row["pinned"] else ""
            if row["delta"] is None:
                if not blocked:
                    add(prefix+"剩余候选组数不足，只增加"+label+"仍无解。")
                    continue
                reasons = []
                for code in row["blockers"]:
                    records = [x for x in blocked if code in x[1]]
                    groups,_,used = records[0]
                    if code=="capacity":
                        g = next(g for g in groups if allocation["need"][g]>allocation["capacity"][g])
                        example = f"{g} 需 {allocation['need'][g]} 次，上限 {allocation['capacity'][g]} 次"
                    else:
                        measure = "分钟" if code.endswith("minutes") else "次"
                        example = f"{' + '.join(groups)} {'单组最高' if code.startswith('group_') else '合计'}需 {used[code]} {measure}，上限 {inverse['limits'][code]} {measure}"
                    reasons.append(f"{LABEL[code]}挡住 {len(records)} 种，例如 {example}")
                add(prefix+f"只增加{label}仍无解。{len(blocked)} 种目标组合均违反其他限制。"
                    +"。".join(reasons)+"。同一组合可能违反多项。")
                continue
            best = F(row["delta"])
            winners = row["solutions"]
            needed = candidates[0][2][dimension]
            if best==0:
                proof = f"最低用量 {needed} {unit}，当前 {base} {unit} 已足够。"
            elif whole and dimension.endswith("minutes"):
                proof = f"最低用量 {needed} 减当前 {base}，差额按整分钟向上取整。"
            else:
                proof = f"最低用量减当前上限为 {needed} − {base} = {best} {unit}。"
            ties = f"其中 {len(winners)} 种并列最优。" if len(winners)>1 else ""
            add(prefix+f"{label}至少增加 {best} {unit}。"+proof+
                f"共有 {len(candidates)} 种满足其他限制的组合。"+ties)
            for groups in winners[:4]:
                terms = [f"{g} {allocation['need'][g]} 次 × {rates[g]} 分钟" for g in groups]
                cost = sum(allocation["need"][g]*F(rates[g]) for g in groups)
                add(" + ".join(terms)+f"，共 {cost} 分钟。")
            if len(winners)>4:
                add("仅列前四种最优组合。")
            if len(candidates)>len(winners):
                other,groups,_ = candidates[len(winners)]
                add("次优组合 "+" + ".join(groups)+f" 需增加 {other} {unit}。")
            if blocked:
                reasons = sorted({LABEL[k] for _,codes,_ in blocked for k in codes})
                add(f"另有 {len(blocked)} 种组合受"+"、".join(reasons)+"限制。")


class InverseDialogue(ConversionDialogue):
    """Store a private copy, never a client-supplied allocation or commitment."""

    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._forward = self._goal = None

    def _discard(self):
        self._forward = self._goal = self._plan = self._proof = None
        self._saved = self._pending = self._limits = self._bound = None
        self._source.splits = {}

    def start(self,question):
        with self._lock:
            try:
                text = compact(question)
                goal = None
                if self._forward is not None:
                    remaining = sum(v>0 for v in self._forward["allocation"]["need"].values())
                    goal = parse(text,self._goal,remaining=remaining)
                if goal is None:
                    answer = super().start(question)
                    if answer.get("allocation"):
                        self._forward = deepcopy(answer)
                        self._goal = None
                    elif self._plan is None or self._saved is None:
                        self._forward = self._goal = None
                    return answer
                need(self._saved is not None,"missing_plan","clarify")
                self._guard(self._saved)
                result = self._reverse(goal)
                self._guard(self._saved)
                self._goal = goal
                return result
            except Stop as error:
                if error.level=="clarify":
                    try:
                        if self._saved:
                            self._guard(self._saved)
                    except Stop as changed:
                        error = changed
                    else:
                        return dict(status="clarify",reason=error.code,
                                    question=ASK.get(error.code,ASK["inverse_scope"]))
                self._discard()
                return dict(status=error.level,reason=error.code)

    def _reverse(self,goal):
        forward = self._forward
        allocation = forward["allocation"]
        need(forward.get("reason")!="time_budget","time_budget","clarify")
        inverse,details = solve(goal,allocation)
        refs = sorted({r for line in forward["lines"] for r in line["sources"]})
        result = dict(status="verified",inverse=inverse,subject=forward["subject"],
                      fields=list(forward["fields"]),target=list(forward["target"]),
                      applied=False,financial=False,feasible=None,lines=[])
        explain(result,inverse,details,forward,refs,goal.whole)
        if goal.compare:
            alternate,other = compare(goal,allocation)
            result["comparison"] = alternate
            explain(result,alternate,other,forward,refs,goal.whole)
        if forward.get("reason") in ("conflict","incomplete"):
            result.update(status="partial",reason=forward["reason"],question=forward["question"])
            result["lines"].append(dict(text=forward["question"],sources=[]))
        result["lines"].append(dict(text="仅作情景核算，未调整上限或执行分配，不代表实际效果或收益。",sources=[]))
        return result
