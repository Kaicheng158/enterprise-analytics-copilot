"""Spoken counterfactuals with a separate, revocable clarification draft."""
from dataclasses import dataclass
from fractions import Fraction as F
import re

from ..business import compact
from ..conversion.plan import SOURCE
from ..core import Stop,need
from ..joint import ASK,LABEL,JointDialogue,render
from ..joint.tools import FIELDS,Scenario,investigate
from ..sensitivity import RESTORE,fmt
from .language import CANCEL,CHOICE,CUE,OPTIONS,bind,propose

QUESTIONS = dict(ASK,
    spoken_scope="请指明每次耗时、单位时间产出或哪项工时上限，以及增减幅度。未更改原候选。",
    spoken_goal="所问组数与已核验目标不一致，请先确认目标组数。",
    spoken_reference="当前没有可接续的变化，请说明变化的量和幅度。",
    spoken_rate="效率必须大于零，请确认单位时间产出的变化幅度。")


@dataclass(frozen=True)
class Draft:
    proof: object
    changes: tuple

    def prompt(self):
        changes = dict(self.changes)
        pct = changes["demand"][1]
        more,less = ("增加","下降") if pct>=0 else ("减少","提高")
        amount = fmt(abs(pct))+"%"
        retained = [f"{LABEL[k]}{'增加' if value>=0 else '减少'}{fmt(abs(value))}%"
                    for k,(_,value) in changes.items() if k!="demand"]
        hint = "待确认情景中另有"+"、".join(retained)+"。" if retained else ""
        return dict(status="clarify",reason="spoken_unit",
                    question=f"指每次耗时{more}{amount}，还是效率（单位时间产出）{less}{amount}？"
                             f"{hint}可答“按耗时算”或“按效率算”，也可取消或回到原案。")


class SpokenDialogue(JointDialogue):
    def __init__(self,*args,carry=True,**kwargs):
        super().__init__(*args,**kwargs)
        self._carry = carry
        self._draft = None

    def _discard(self):
        self._draft = None
        super()._discard()

    def _commit(self,proof,changes):
        kind,raw = changes.get("demand",("demand",F(0)))
        if kind=="pace":
            pending = Draft(proof,tuple(changes.items()))
            self._guard(self._saved)
            self._draft = pending if self._carry else None
            return pending.prompt()
        if kind=="rate":
            need(raw>-100,"spoken_rate","clarify")
            changes["demand"] = ("demand",-100*raw/(100+raw))
        scenario = Scenario(**{k:x for k,(_,x) in changes.items()})
        result,steps,work = investigate(self._forward["allocation"],proof,scenario,
                                        full=self._full_joint,cached=self._cache_joint)
        answer = render(self._original,result,"detail",steps,work)
        if kind=="rate":
            note = f"固定工作量，效率为原来的 {fmt(100+raw)}%，每次耗时乘 100÷{fmt(100+raw)}。"
        else:
            note = "按每次耗时的直接变化计算，保留原目标和次数限制。"
        answer["lines"].insert(0,dict(text=note,sources=list(answer["lines"][0]["sources"])))
        self._guard(self._saved)
        self._cache_joint = (proof,scenario,result)
        self._draft = self._stress = None
        return answer

    def _spoken(self,text):
        need(self._original and self._saved and self._previous and self._basis and self._active,
             "sensitivity_context","clarify")
        proof = self._original["proposal"]
        pending = self._draft
        need(not pending or pending.proof is proof,"candidate_mismatch")
        plan = propose(text,bool(pending))
        changes = bind(text,plan,proof["goal"],bool(pending))
        if plan.operation=="cancel":
            need(pending,"spoken_reference","clarify")
            self._guard(self._saved)
            self._draft = None
            return dict(status="cancelled",question="已取消待确认的变化，保留上次核验结果。")
        if plan.operation in OPTIONS:
            need(pending,"spoken_reference","clarify")
            changes = dict(pending.changes)
            pace = changes["demand"][1]
            changes["demand"] = ("demand",pace) if plan.operation=="duration" else ("rate",-pace)
        elif plan.operation=="edit":
            if pending:
                base = dict(pending.changes)
            elif self._cache_joint:
                base = {k:(k,v) for k,v in zip(FIELDS,self._cache_joint[1].vector,strict=True)}
            elif self._stress and not self._stress.group and not self._stress.interval:
                base = {self._stress.axis:(self._stress.axis,self._stress.percent)}
            else:
                need(False,"spoken_reference","clarify")
            changes = {**base,**changes}
        return self._commit(proof,changes)

    def start(self,question):
        with self._lock:
            try:
                if self._original:
                    self._guard(self._saved)
                text = compact(question)
                if text in RESTORE:
                    self._draft = None
                    return super().start(question)
                # The existing source selector rebuilds the frontier and invalidates the old proof.
                selector = re.sub(r"^(?:改用|换用|改按|换成|改成|切换成)(?=(?:我的)?(?:假设|核准))","按",text)
                selecting = SOURCE.fullmatch(selector.removesuffix("算"))
                if selecting:
                    question = selector
                if self._original and not selecting:
                    if re.search(r"(?:改用|改按|换|切换|改成).{0,8}(?:来源|数据源|口径|假设|核准)",text):
                        self._discard()
                        need(False,"sensitivity_source","clarify")
                    if SOURCE.search(selector):
                        # A qualifier embedded in an unaccepted scenario selects no source.
                        self._draft = None
                        need(False,"sensitivity_source","clarify")
                    if CUE.search(text) or CHOICE.fullmatch(text) or CANCEL.fullmatch(text):
                        return self._spoken(text)
                    if self._draft and not re.search(r"[0-9]+(?:分钟|小时|次)|环比|同比",text):
                        if "%" in text:
                            return self._spoken(text)
                        self._guard(self._saved)
                        return self._draft.prompt()
                if not self._original and (CHOICE.fullmatch(text) or CANCEL.fullmatch(text)):
                    if self._saved:
                        self._guard(self._saved)
                    need(False,"spoken_reference","clarify")
                self._draft = None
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
                                    question=QUESTIONS.get(error.code,QUESTIONS["spoken_scope"]))
                self._discard()
                return dict(status=error.level,reason=error.code)
