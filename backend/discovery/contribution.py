"""Additive partition of a directed gap, with no causal interpretation."""
from fractions import Fraction

from .answer import percent
from .core import need
from .investigation import Investigation
from .reference import earlier, ordered


def contributions(source,catalog,saved):
    need(catalog.segments and saved.policy!="literal","split_scope","clarify")
    report = saved.report
    fact = report["measure"]
    fields = fact["fields"]
    share = len(fields)==2
    need(not share or catalog.allow_mix,"mix_scope","clarify")
    need(not saved.relative,"relative_contribution","clarify")
    checks = Investigation(source,catalog,report["periods"],saved.scope)
    checks.receipts.update(fact["citations"])
    checks.totals.update(saved.totals)
    groups,events = checks.read(fields[0],True)
    refs = [events]
    denominators = (1,1)
    if share:
        exposures,pop = checks.read(fields[1],True)
        need(set(groups)==set(exposures),"group_alignment")
        need(all(x<=n for k in groups for x,n in zip(groups[k],exposures[k])),"invalid_rate")
        denominators = saved.totals[fields[1]]
        need(min(denominators)>0,"zero_base")
        refs.extend([pop,fact["citations"][0]])
    sign = -1 if earlier(saved) else 1
    scale = 100 if share else 1
    values = {k:sign*scale*(Fraction(y,denominators[1])-Fraction(x,denominators[0]))
              for k,(x,y) in groups.items()}
    total = sign*scale*Fraction(fact["delta"])
    need(sum(values.values())==total,"contribution_total")
    def display(value):
        magnitude = percent(abs(value)/100,"个百分点") if share else str(abs(value))+"次"
        sign = "+" if value>0 else "-" if value<0 else ""
        if magnitude.startswith("约"):
            return "约"+sign+magnitude[1:]
        if magnitude.startswith("小于"):
            return ("正" if value>0 else "负")+"向幅度"+magnitude
        return sign+magnitude
    aligned = {k:v if total>0 else -v for k,v in values.items()}
    leaders = sorted(k for k,v in aligned.items() if v==max(aligned.values())) if total else []
    subject,reference = ordered(saved)
    parts = dict(subject=subject,reference=reference,unit="percentage_point" if share else "count",
                 total=str(total),values={k:str(v) for k,v in values.items()},leaders=leaders,causal=False)
    text = f"{subject[:7]} 相比 {reference[:7]} 的总体差额为{display(total)}。"
    if leaders:
        text += "同方向贡献最大的是" + "、".join(leaders) + "。"
    else:
        text += "总体持平，没有净变化方向。"
    text += "，".join(f"{k} {display(v)}" for k,v in sorted(values.items()))+"。"
    if share:
        text += "各组分子分别除以对应月份的总体分母。"
    text += "这是差额分解，不能据此确定原因。"
    checks.guard()
    return dict(report,contribution=parts,lines=[dict(text=text,sources=refs),*report["lines"]])
