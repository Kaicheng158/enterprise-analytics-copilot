"""Directed questions over a chronological, authorized two-month analysis."""
from dataclasses import dataclass
from fractions import Fraction
import re

from .answer import percent
from .core import need
from .intent import normalize


@dataclass(frozen=True)
class Comparison:
    earlier_first: bool
    operator: str
    unit: str | None
    asks_why: bool
    claimed: Fraction | None


PERIOD = re.compile(
    r"(?P<latest>上(?:个)?(?:完整)?月)|(?P<prior>再?前一?个?月|前月|上上月)"
    r"|(?P<annual>去年同期|上年同期)|(?P<partial>本月|这个月|当月)"
)
PREDICATE = re.compile(
    r"(?:是不是|是否|有没有)?(?:更|还)?"
    r"(?P<word>高还是低|低还是高|多还是少|少还是多|(?:哪个月?|谁)(?:更)?[高低多少]|相差|差距是|差额是|差|一样|相同|相等|持平|高出|低于|增加|减少|上升|下降|提高|降低|高|低|多|少)"
    r"(?:了)?(?:多少|几|(?P<claim>[0-9]{1,18}(?:[.][0-9]{1,12})?))?(?P<unit>个百分点|次)?(?:了)?(?:吗|呢|呀|啊|么)?[?。!.]*$"
)
# A standalone connector is distinct from the metric and window vocabulary.
CONNECTOR = re.compile(r"比起|相比|(?<![占环同])比(?!例|率)|跟|与|和")
CORRECTION = re.compile(r"^(?:不对[,。]?)?(?:改为|更正为|改成|更正[:，,])")
OP = {"多":"gt", "高":"gt", "少":"lt", "低":"lt",
      "高出":"gt", "低于":"lt", "增加":"gt", "减少":"lt", "上升":"gt",
      "下降":"lt", "提高":"gt", "降低":"lt", "一样":"eq", "持平":"eq", "相同":"eq", "相等":"eq"}


def prepare(question, terms):
    """Keep business fields in place; extract only an unambiguous time predicate."""
    need(type(question) is str and 0 < len(question.strip()) <= 400, "unsupported", "clarify")
    text = CORRECTION.sub("", normalize(question), count=1)
    predicate = PREDICATE.search(text)
    if not predicate:
        return text, None
    # Do not interpret the tail of a count cue as a predicate.
    prefix = text[:predicate.start()]
    if prefix.endswith("多") and predicate[0].startswith("少"):
        return text, None
    why = prefix.startswith("为什么")
    if why:
        prefix = prefix.removeprefix("为什么")
    operator = OP.get(predicate["word"], "gap")
    claimed = Fraction(predicate["claim"]) if predicate["claim"] else None
    if claimed is not None:
        need(operator in ("gt", "lt") and predicate["unit"], "unsupported", "clarify")
    # A glossary name must not be consumed as a temporal argument or predicate.
    need(isinstance(terms, dict) and all(
        type(names) in (list, tuple) and all(type(t) is str for t in names)
        for names in terms.values()), "glossary")
    masked = prefix
    for name in sorted({normalize(t) for names in terms.values() for t in names},
                       key=len, reverse=True):
        if name:
            need(text.count(name) == prefix.count(name), "comparison_time", "clarify")
            masked = masked.replace(name, "＿"*len(name))
    need(not re.search("还是|这段时间|最近", masked), "comparison_time", "clarify")
    dates = list(PERIOD.finditer(masked))
    kinds = [d.lastgroup for d in dates]
    need("partial" not in kinds and len(dates) <= 2 and len(set(kinds)) == len(dates),
         "comparison_time", "clarify")
    windows = re.findall("环比|同比", masked)
    need(len(windows) <= 1, "comparison_time", "clarify")
    connectors = list(CONNECTOR.finditer(masked))
    earlier_first = bool(kinds and kinds[0] != "latest")
    if len(dates) == 2:
        left, right = dates
        need("latest" in kinds and not windows, "comparison_time", "clarify")
        between = [m[0] for m in connectors if left.end() <= m.start() < right.start()]
        after = [m[0] for m in connectors if m.start() >= right.end()]
        front = [m[0] for m in connectors if m.end() <= left.start()]
        if front:
            # "Compared with A, is B higher?" puts the reference first.
            need(not after and ((front in (["比起"], ["相比"]) and not between)
                 or (front in (["跟"], ["与"], ["和"]) and between == ["相比"])),
                 "comparison_time", "clarify")
            earlier_first = not earlier_first
            prefix = prefix.replace("比起", "相比")
        else:
            need(len(between) == 1, "comparison_time", "clarify")
            if between[0] in ("跟","与","和"):
                need(after in (["比"],["相比"]) or (not after and operator in ("eq","gap")),
                     "comparison_time", "clarify")
            else:
                need(not after and between[0] in ("比","相比"), "comparison_time", "clarify")
    else:
        # A missing baseline stays unresolved until the server's time choice.
        need(not connectors and kinds in ([], ["latest"]), "comparison_time", "clarify")
        need(not windows or kinds == ["latest"], "comparison_time", "clarify")
    # Keep temporal substitutions outside aliases even if a name contains a date.
    if "上上月" in prefix:
        need("上上月" in masked, "comparison_time", "clarify")
        prefix = prefix.replace("上上月", "前一个月")
    return prefix, Comparison(earlier_first, operator, predicate["unit"], why, claimed)


def present(report, plan, terms):
    """Use exact amounts for truth and sign. Preserve timeline and follow-up."""
    if not plan or report["status"] != "verified":
        return report
    measure = report["measure"]
    before, after = Fraction(measure["before"]), Fraction(measure["after"])
    old, new = report["periods"]
    need(old < new and after-before == Fraction(measure["delta"]), "inconsistent_timeline")
    subject, reference = (old,new) if plan.earlier_first else (new,old)
    diff = before-after if plan.earlier_first else after-before
    verdict = {"gt":diff>0, "lt":diff<0, "eq":diff==0, "gap":None}[plan.operator]
    share = measure["unit"] == "share"
    fields = measure["fields"]
    metric = terms[fields[0]][0]
    if share:
        metric += "占" + terms[fields[1]][0] + "的比例"
        amount = percent(abs(diff), "个百分点")
    else:
        metric += "次数"
        amount = str(abs(diff))+"次"
    difference = diff*100 if share else diff
    if plan.claimed is not None:
        verdict = verdict and abs(difference) == plan.claimed
    comparison = dict(subject=subject, reference=reference, operator=plan.operator,
                      matches=verdict, difference=str(difference),
                      unit="percentage_point" if share else "count")
    if plan.claimed is not None:
        comparison["claimed_magnitude"] = str(plan.claimed)
    text = {True:"是的，", False:"不是，", None:""}[verdict]
    text += f"{subject[:7]} 的{metric}"
    if diff:
        text += f"比 {reference[:7]} " + ("高" if diff>0 else "低") + amount + "。"
    else:
        text += f"与 {reference[:7]} 持平，差额为{amount}。"
    if plan.asks_why:
        text += "这些数据不足以判断原因。"
    line = dict(text=text, comparison=comparison, sources=list(measure["citations"]))
    return dict(report, lines=[line, *report["lines"]])
