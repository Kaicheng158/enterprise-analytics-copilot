"""Read-only checks of user alternatives within one authorized frontier."""
from copy import deepcopy
from fractions import Fraction as F

from ..business import compact
from ..conversion import SOURCES
from ..core import Stop,need
from ..frontier import FrontierDialogue
from ..inverse import LABEL
from .language import bind,intent
from .tools import verify


QUESTIONS = {
    "candidate_scope":"请分别指定共享和逐组的增量或上限。若要沿用上一候选，请说明在哪一项上追加。",
    "candidate_source":"不能跨来源拼接。请先选择核准数据或用户假设，再核验同一来源的方案。",
    "candidate_evidence":"部分组缺少有效工时，请先补齐换算证据。",
    "candidate_context":"当前没有可引用的联合方案或上一候选。请按当前条件重新生成方案。",
    "candidate_lock":"不同锁定条件不能拼接，请先指定要保留的原方案编号。",
    "candidate_groups":"请指定同一范围内满足目标组数及锁定要求的分组。",
    "candidate_missing":"固定约束下没有可取最小值的方案，可给出具体候选核验。",
}


def render(forward,result,steps,work):
    refs = sorted({r for line in forward["lines"] for r in line["sources"]})
    data = forward["allocation"]
    lines = []
    def add(text):
        lines.append(dict(text=text,sources=list(refs)))

    pool,local = result["candidate"]
    timed = result["axes"][0]=="pool_minutes"
    unit = "分钟" if timed else "次"
    rates = data["variants"][result["source"]]["minutes"]
    choices = result["plans"]
    conclusion = ("可以" if choices else "不行")
    add(f"{conclusion}。按{SOURCES[result['source']]}，固定分母，目标新增达标 {result['goal']} 组。"
        f"候选共享 {pool}，每组 {local} {unit}。")
    fixed = [f"{LABEL[k]} {v} {'分钟' if k.endswith('minutes') else '次'}"
             for k,v in sorted(result["limits"].items()) if k not in result["axes"]]
    if data["capacity"]:
        fixed.append("核准容量")
    if fixed:
        add("、".join(fixed)+"保持不变。")
    if result["pinned"]:
        add("保持锁定 "+"、".join(result["pinned"])+"。")
    if result.get("restricted"):
        add("仅核验 "+"、".join(result["restricted"])+"。")
    def show(groups):
        uses = [data["need"][g]*(F(rates[g]) if timed else 1) for g in groups]
        details = " + ".join(f"{g} {n}" for g,n in zip(groups,uses,strict=True))
        return f"{details}，合计 {sum(uses)}，单组最高 {max(uses)} {unit}"
    if choices:
        add(f"共 {len(choices)} 种符合条件的组合。"+"。".join(show(g) for g in choices[:3])+"。")
        if len(choices)>3:
            add("仅列前三种，未指定优先级。")
    elif result["blocked"]:
        add("仅提高这两项仍无解，候选受"+"、".join(LABEL[k] for k in result["blocked"])+"限制。")
    else:
        for point in result["repairs"]:
            x,y = point["add"]
            shortage = "、".join(f"{axis}还差 {n} {unit}" for axis,n in (("共享",x),("每组",y)) if F(n))
            add(shortage+"。"+show(point["plans"][0])+
                (f"，共 {len(point['plans'])} 种并列组合。" if len(point["plans"])>1 else "。"))
        if len(result["repairs"])>1:
            add("任选一种补救即可。共享和每组上限不能互相抵扣。")
    add("仅核算资源条件，未改变原上限或执行分配。")
    return dict(status="verified",proposal=result,steps=steps,work=work,applied=False,financial=False,
                feasible=None,lines=lines,subject=forward["subject"],fields=list(forward["fields"]),
                target=list(forward["target"]))


class ProposalDialogue(FrontierDialogue):
    def __init__(self,*args,fixed=False,fixed_check=None,**kwargs):
        super().__init__(*args,fixed=fixed,**kwargs)
        self._proposal_fixed = fixed if fixed_check is None else fixed_check
        self._basis = self._previous = None

    def _discard(self):
        self._basis = self._previous = None
        super()._discard()

    def _joint(self,request):
        answer = super()._joint(request)
        self._basis = deepcopy(answer["frontier"])
        self._previous = None
        return answer

    def start(self,question):
        with self._lock:
            try:
                text = compact(question)
                if not intent(text,self._active,self._previous):
                    self._previous = None
                    answer = super().start(question)
                    if not self._active:
                        self._basis = self._previous = None
                    return answer
                if self._saved:
                    self._guard(self._saved)
                need(self._active and self._basis and self._saved and self._forward,
                     "candidate_context","clarify")
                source,goal,pin,candidate = bind(text,self._active,self._basis,self._previous)
                proof,steps,work = verify(self._forward["allocation"],self._active,source,
                                         goal,pin,candidate,fixed=self._proposal_fixed)
                answer = render(self._forward,proof,steps,work)
                self._guard(self._saved)
                self._previous = candidate
                return answer
            except Stop as error:
                self._previous = None
                if error.level=="clarify":
                    try:
                        if self._saved:
                            self._guard(self._saved)
                    except Stop as changed:
                        error = changed
                    else:
                        return dict(status="clarify",reason=error.code,
                                    question=QUESTIONS.get(error.code,QUESTIONS["candidate_scope"]))
                self._discard()
                return dict(status=error.level,reason=error.code)
