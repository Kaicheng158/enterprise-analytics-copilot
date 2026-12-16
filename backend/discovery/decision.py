"""Bounded decision follow-ups over verified, server-owned comparison evidence."""
from dataclasses import dataclass, replace
from fractions import Fraction
import re

from .answer import percent
from .business import compact
from .contribution import contributions
from .core import Stop, need
from .dialogue import InvestigationDialogue
from .investigation import Investigation
from .mix import decomposition
from .reference import earlier, ordered


@dataclass(frozen=True)
class Target:
    """Trusted configuration for one source, ordered field pair and eligible months."""

    scope: str
    fields: tuple[str, str]
    months: tuple[str, ...]
    direction: str
    percent: int

    def __post_init__(self):
        need(self.direction in ("higher", "lower") and type(self.percent) is int
             and 0 <= self.percent <= 100 and type(self.fields) is tuple
             and type(self.months) is tuple, "target_policy")


# Only accept a complete objective fragment. Never strip negation, filters or dates.
OBJECTIVES = {
    "within": r"(?:组内|自身|本组)(?:比例|比率)?(?:变化|变动|波动)(?:幅度)?",
    "net": r"(?:对?(?:总体|整体|全局)的?)?(?:净变化的?)?贡献",
    "gap": r"可?(?:改善|提升|改进)(?:的)?空间|达标缺口|距目标的缺口",
    "open": r"(?:优先|先)(?:看|查|关注|调查|处理|排查)",
}
LEAD = r"(?:那|请|再)?(?:我|我们)?(?:该|应该|要)?(?:按|看|看看)?"
GROUP = r"(?:哪一?个组|哪一?组|哪个分组|各组|谁|哪里|哪儿)"
TAIL = r"(?:最大|最多|多少|有多大|看)?(?:的是|是)?"
LIMIT = re.compile("赚|利润|收益|成本|回报|导致|造成|因果|能省|预算|投资|归因")


def objective(text, after_decision):
    if after_decision and re.fullmatch(r"(?:继续|再)(?:查|追查|调查)(?:一下)?", text):
        return "follow"
    if re.fullmatch(rf"{LEAD}{GROUP}(?:的)?(?:变化|波动)(?:幅度)?最大(?:呢)?",text):
        return "within"
    if LIMIT.search(text) or (after_decision and re.search("原因|为什么|为啥", text)):
        return "stop"
    for name, cue in OBJECTIVES.items():
        if re.fullmatch(rf"{LEAD}(?:{GROUP}(?:的|该|应该|要)?)?(?:{cue}){TAIL}(?:{GROUP})?(?:呢|吗)?", text):
            return name
    return None


def card(values, unit):
    scores = {k: abs(v) if unit == "pp" else v for k, v in values.items()}
    top = max(scores.values())
    return dict(values={k: str(v) for k, v in values.items()}, unit=unit,
                leaders=sorted(k for k,v in scores.items() if v == top and top > 0))


def panels(goal, mode, target, mix):
    available = ["within"]
    if mix:
        available.append("net")
    if target:
        available.append("gap")
    return available if goal == "open" or mode == "rule" else [goal]


def investigate_groups(source, catalog, saved, requested, target):
    fact = saved.report["measure"]
    check = Investigation(source, catalog, saved.report["periods"], saved.scope)
    check.totals.update(saved.totals)
    check.receipts.update(fact["citations"])
    a, b = fact["fields"]
    events, ra = check.read(a, True)
    bases, rb = check.read(b, True)
    need(events.keys() == bases.keys(), "group_alignment")
    need(all(x <= n for k in events for x,n in zip(events[k], bases[k])), "invalid_rate")
    i,j = (0,1) if earlier(saved) else (1,0)
    cells = {k: [int(events[k][i]), int(bases[k][i]), int(events[k][j]), int(bases[k][j])]
             for k in sorted(events)}
    cards = {}
    if "within" in requested and all(d and e for _,d,_,e in cells.values()):
        cards["within"] = card({k: 100*(Fraction(x,d)-Fraction(y,e))
                                for k,(x,d,y,e) in cells.items()}, "pp")
    if "net" in requested:
        # The v5 partition checks the signed total and reuses the two cached receipts.
        net = contributions(source, catalog, saved)["contribution"]
        cards["net"] = dict(values=net["values"], leaders=net["leaders"], unit="pp")
    if "gap" in requested and all(d for _,d,_,_ in cells.values()):
        sign = 1 if target.direction == "higher" else -1
        cards["gap"] = card({k: max(0, sign*(Fraction(target.percent*d,100)-x))
                             for k,(x,d,_,_) in cells.items()}, "events")
    check.guard()
    return cards, cells, [*fact["citations"],ra,rb]


def next_check(cards, cells):
    """Inspect weight changes only if the aggregate and group views diverge."""
    if "net" in cards and "within" in cards:
        w,n = cards["within"]["leaders"], cards["net"]["leaders"]
        if w != n:
            a = {k:(Fraction(y),Fraction(x)) for k,(x,d,y,e) in cells.items()}
            b = {k:(Fraction(e),Fraction(d)) for k,(x,d,y,e) in cells.items()}
            _,detail = decomposition(a,b)
            effect = Fraction(detail["composition"])
            check = ("可核对规模差异和各组变动。" if not effect
                     else "请核对各组分母占比。")
            return ("mix", "组内与总体首位不同。按参照期权重，组内项为"
                    +percent(detail["within"],"个百分点")+"，权重项为"
                    +percent(effect,"个百分点")+"。"+check)
    if set(cards)=={"gap"} and not cards["gap"]["leaders"]:
        return "met", "既定目标下没有剩余缺口，停止外推。"
    if "gap" in cards and cards["gap"]["leaders"]:
        return "feasibility", "下一步核实目标可达性、资源和干预成本。"
    if any(c["leaders"] for c in cards.values()):
        return "coverage", "请先核对领先组的分母规模和两期覆盖。"
    return "flat", "当前口径下没有可区分的优先组。"


def render(result, refs):
    cards, cells = result["cards"], result["cells"]
    subject,ref = result["subject"][:7],result["reference"][:7]
    lines = []

    def add(text):
        lines.append(dict(text=text, sources=list(refs)))

    add(f"{subject} 相比 {ref}。"+("优先级取决于目标，请选择口径。" if result["goal"]=="open" else ""))
    for kind, data in cards.items():
        leaders = "、".join(data["leaders"])
        if kind=="within":
            title = "组内比例按变化幅度排序，保留方向"
            empty = "各组均持平"
        elif kind=="net":
            delta = sum(map(Fraction,data["values"].values()))
            title = "总体贡献按各组分子除以各期总体分母之差计算，净变化为"+percent(delta/100,"个百分点")
            if delta:
                title += "，按同向贡献排序"
            empty = "总体持平，无净变化方向"
        else:
            direction,rate = result["target"]
            condition = "至少" if direction=="higher" else "至多"
            verb = "增加" if direction=="higher" else "减少"
            title = f"固定 {subject} 各组分母，以{condition} {rate}% 为目标，按尚需{verb}的事件次数排序"
            empty = "均已达标"
        detail = "，".join(k+" "+(v+" 次" if kind=="gap" else percent(Fraction(v)/100,"个百分点"))
                          for k,v in sorted(data["values"].items()))
        add(title+"。"+("首位为"+leaders if leaders else empty)+"。"+detail+"。")
    if result["goal"]=="open" and "gap" not in cards:
        add("缺少适用目标或有效分母，无法比较达标空间。")
    if result["goal"]=="open" and "within" not in cards:
        add("组内分母含零，无法比较完整的组内变化。")
    if result["goal"]=="open" and "net" not in cards:
        add("当前未开放总体贡献分解。")
    if "gap" in cards:
        add("估算次数可含小数。分子/分母（"+subject+"）为"
            +"，".join(f"{k} {x}/{d}" for k,(x,d,_,_) in cells.items())+"。")
    action, note = next_check(cards,cells)
    add(note+"这里只描述差额，不能确认因果、实际可改善量或收益。")
    result.update(lines=lines, next_check=action)
    return result


class DecisionDialogue(InvestigationDialogue):
    def __init__(self, *args, target=None, mode="adaptive", **kwargs):
        super().__init__(*args, **kwargs)
        need(mode in ("rule", "adaptive"), "decision_policy")
        need(target is None or (type(target) is Target and target.fields in self._catalog.ratios
             and set(target.months) <= set(self._catalog.periods)), "target_policy")
        self._target = target
        self._mode = mode
        self._decision = None

    def start(self, question):
        with self._lock:
            try:
                goal = objective(compact(question), self._decision)
            except Stop:
                goal = None
            previous, self._decision = self._decision, None
            if goal=="follow":
                # A single-axis finding can be cross-checked. Further attribution
                # after a joint check needs new evidence, not another identical read.
                goal = "open" if previous=="cross_check" else "stop"
            if not goal:
                return super().start(question)
            saved, self._saved = self._saved, None
            self._pending = None
            if not saved:
                return dict(status="clarify", reason="missing_context",
                            question="请先说明要比较的指标、分母和月份。")
            try:
                self._guard(saved)
                self._source.splits = dict(saved.splits)
                result = self._decide(saved, goal)
                self._guard(saved)
                self._saved = replace(saved, splits=dict(self._source.splits))
                cross = goal in ("within","net") and result.get("next_check")=="coverage"
                self._decision = "cross_check" if cross and self._catalog.allow_mix else "done"
                return result
            except Stop as error:
                return dict(status=error.level, reason=error.code)
            finally:
                self._source.splits = {}

    def _decide(self, saved, goal):
        subject, ref = ordered(saved)
        fields = list(saved.report["measure"]["fields"])
        result = dict(subject=subject, reference=ref, fields=fields, goal=goal,
                      causal=False, financial=False, cards={})

        def halt(reason, message):
            return dict(result, status="stop" if reason=="insufficient" else "clarify",
                        reason=reason, lines=[dict(text=message, sources=[])])

        if goal=="stop":
            return halt("insufficient","仅凭汇总不能判断因果、成本或收益。需补充干预对照、成本和单位价值。")
        catalog = self._catalog
        if tuple(fields) not in catalog.ratios or saved.relative:
            return halt("metric","请先确认授权比例及百分点口径。")
        if not catalog.segments or saved.policy=="literal" or (goal=="net" and not catalog.allow_mix):
            return halt("split_scope","请确认分组和差额分解权限。")
        target = self._target
        if target and (target.fields!=tuple(fields) or subject not in target.months
                       or saved.scope!=target.scope):
            target = None
        if goal=="gap" and not target:
            return halt("target","请先确认此口径在该月的适用目标、方向和适用范围。")
        requested = panels(goal,self._mode,target,catalog.allow_mix)
        cards,cells,refs = investigate_groups(self._source,catalog,saved,requested,target)
        if not cards or (goal!="open" and goal not in cards):
            return halt("group_base","组内分母为零，无法按该口径完整比较。请核对覆盖。")
        scenario = [target.direction,target.percent] if "gap" in cards else None
        return render(dict(result,status="verified",cards=cards,cells=cells,target=scenario),refs)
