"""Read-only multi-constraint investigation within the existing authorized dialogue."""
from ..business import compact
from ..conversion import SOURCES
from ..conversion.plan import SOURCE
from ..core import Stop,need
from ..inverse import ASK,InverseDialogue,LABEL
from .language import parse
from .tools import investigate


PROMPT = dict(ASK,
    axes="未调整任何限制。请确认是否允许同时测算共享和逐组两个既有上限，并指明工时或次数。",
    locked_source="方案编号只在原来源下有效。请先确认锁定组，再切换效率来源。",
    preference="要优先少加共享额度还是逐组额度？也可不设偏好。",
    missing_goal="请先确定要多达标几组，以及是否锁定原方案，再指定可调整的上限。")


def render(forward,request,frontier,steps):
    data = forward["allocation"]
    refs = sorted({r for line in forward["lines"] for r in line["sources"]})
    lines = []
    def add(text):
        lines.append(dict(text=text,sources=list(refs)))

    result = dict(status="verified",frontier=frontier,steps=steps,lines=lines,applied=False,
                  financial=False,feasible=None,subject=forward["subject"],fields=list(forward["fields"]),
                  target=list(forward["target"]))
    unit = "分钟" if request.unit=="minutes" else "次"
    pool,group = request.axes
    limits = data["limits"]
    fixed = [f"{LABEL[k]} {v} {'分钟' if k.endswith('minutes') else '次'}"
             for k,v in sorted(limits.items()) if k not in request.axes]
    if data["capacity"]:
        fixed.append("核准容量")
    side,percent = forward["target"]
    threshold = "至少" if side=="higher" else "至多"
    lock = "保留原方案最低分配" if request.goal.keep else "允许重排"
    add(f"{forward['subject'][:7]} {forward['label']}{threshold} {percent}%，固定分母，{lock}。"
        f"原共享 {limits[pool]}、每组 {limits[group]} {unit}。"
        +("、".join(fixed)+"不变。" if fixed else ""))
    if any(case["points"] for branch in frontier["branches"].values() for case in branch.get("cases",[])):
        add(("各组用量为次数×每次分钟。" if unit=="分钟" else "")+
            "共享看合计，每组看最大值，各自只补缺口。")
    if request.goal.whole and unit=="分钟":
        add("增量按整分钟向上取整。")
    for source,branch in frontier["branches"].items():
        title = SOURCES[source]
        if "unknown" in branch:
            add(title+"中"+"、".join(branch["unknown"])+"缺少换算依据，无法证实最低方案或无解。")
            continue
        add(f"{title}下，新增达标从最多 {branch['current']} 组到目标 {branch['goal']} 组。")
        rates = data["variants"][source]["minutes"]
        for case in branch["cases"]:
            if case["pinned"]:
                add("锁定 "+"、".join(case["pinned"])+"。")
            if case["blocked"]:
                add("同时提高两项仍无解。候选受"+"、".join(LABEL[k] for k in case["blocked"])+"限制。")
                continue
            if len(case["points"])>1:
                if request.preference:
                    add("按指定偏好，优先少加"+LABEL[request.preference]+"。")
                else:
                    add("各方案各省一项，不能把两项最低值拼用，未指定优先级。")
            for point in case["points"]:
                x,y = point["add"]
                mark = "符合偏好，" if case["preferred"]==point["add"] else ""
                plans = []
                for groups in point["plans"]:
                    terms = [g+" "+str(data["need"][g])+
                             ("×"+rates[g] if unit=="分钟" else "") for g in groups]
                    plans.append(" + ".join(terms))
                add(f"{mark}共享 +{x}，每组 +{y} {unit}。" + " 或 ".join(plans)+"。")
    if forward.get("reason") in ("conflict","incomplete"):
        result.update(status="partial",reason=forward["reason"],question=forward["question"])
        add(forward["question"])
    add("仅作情景测算，未执行分配，不保证效果或收益。")
    return result


class FrontierDialogue(InverseDialogue):
    def __init__(self,*args,fixed=False,**kwargs):
        super().__init__(*args,**kwargs)
        self._active = None
        self._fixed = fixed

    def _discard(self):
        self._active = None
        super()._discard()

    def _joint(self,request):
        self._guard(self._saved)
        frontier,steps = investigate(request,self._forward["allocation"],fixed=self._fixed)
        answer = render(self._forward,request,frontier,steps)
        self._guard(self._saved)
        self._active = request
        return answer

    def start(self,question):
        with self._lock:
            try:
                text = compact(question)
                active = self._active
                request = parse(text,self._goal,active) if self._forward else None
                if request:
                    need(self._saved is not None,"missing_goal","clarify")
                    return self._joint(request)
                selecting = active and SOURCE.fullmatch(text.removesuffix("算"))
                if selecting and active.goal.option:
                    need(False,"locked_source","clarify")
                self._active = None
                answer = super().start(question)
                if selecting and answer.get("allocation"):
                    self._goal = active.goal
                    return self._joint(active)
                return answer
            except Stop as error:
                if error.code not in ("preference","locked_source"):
                    self._active = None
                if error.level=="clarify":
                    try:
                        if self._saved:
                            self._guard(self._saved)
                    except Stop as changed:
                        error = changed
                    else:
                        return dict(status="clarify",reason=error.code,
                                    question=PROMPT.get(error.code,PROMPT["axes"]))
                self._discard()
                return dict(status=error.level,reason=error.code)
