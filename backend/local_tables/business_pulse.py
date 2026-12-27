"""Bounded business review. The signed parent must use the same planning mode."""

from decimal import Decimal as D, localcontext, ROUND_HALF_UP
import re

from .decision_scope import describe, UNBOUND
from .live_evidence import METRICS, amount, check_scope, usable
from .ranking import bound_report, candidate_panels, check_basis, cost_blocker, limits_for, oversized_items
from .reader import Stop, check

OPEN = re.compile(
    r"(?:生意|业务|经营|业绩|店铺|销售额|营收|营业额|利润|销量).{0,10}(?:如何|怎么样|好不好|好坏|表现|状况|变差|下[滑跌降]|掉了|变少|减少|为什么变|出了什么问题|哪[里儿]有问题)"
    r"|(?:销售额|营收|利润|销量|业绩).{0,6}(?:下跌|跌得|降幅|跌幅|下降|降得|变动|增长|上涨|涨幅|提升|好转)"
    r"|为什么.{0,6}(?:卖不动|卖得差)|有何异常|(?:我|我们)?该先做什么|出了什么问题|经营(?:得)?怎样"
    r"|(?:拖累|拉低|拖后腿|拖了后腿|哪里出了问题|哪里有问题|先解决什么|先处理什么|先看什么|经营体检|经营近况|生意咋样)"
    r"|(?:什么|哪些|哪个|哪款).{0,10}(?:拉动|带动).{0,10}(?:销售额|营收|业绩|利润|增长)"
    r"|(?:怎么|如何)(?:改进|提升|改善)(?:生意|业绩|经营|销售额|销量|利润)|这份数据(?:能)?告诉(?:我|我们)什么|(?:帮我|请).{0,6}(?:看看|分析|诊断).{0,8}(?:经营|生意|业绩)"
    r"|\b(?:how(?: is| are| was| did| has| have|['’]s) (?:the |our |my )?(?:business|store|sales|revenue|profits?|we)\b"
    r"|what (?:changed|is happening) (?:in|with|to) (?:our |my |the )?(?:business|sales|profits?|revenue)\b"
    r"|what (?:went wrong|should (?:we|i) (?:fix|tackle|address) first)|where (?:are we|is the problem)"
    r"|(?:sales|revenue|profits?) (?:are |is |have |has )?(?:drop\w*|fall\w*|fell|down|declin\w*|slip\w*)"
    r"|drag(?:ging|ged)? (?:our |us |the |down )|dr(?:iving|ove) (?:the |our )?(?:decline|drop|increase)"
    r"|which products? (?:fell|declined|dropped|grew|hurt|pulled down|gained|lost ground)"
    r"|(?:decline|drop|fall|increase) in (?:sales|revenue|profits?)|business (?:update|review|performance))", re.I)
UP = re.compile(r"拉动|带动|增量|涨幅|增长|上涨|改善最多|\b(?:grew|gains?|gained|increase|improved|uplift)\b", re.I)
DOWN = re.compile(r"拖累|拉低|拖后腿|跌幅|降幅|下[降滑跌]|\b(?:decline\w*|drop\w*|drag\w*|fell|down)\b", re.I)
RECENT = re.compile(r"(?:最近|近|过去|这)\s*(?:14|十四)\s*天|(?:最近|近|过去|这)\s*(?:两|二|2)\s*周"
                    r"|\b(?:last|past|most recent) (?:14 days|two weeks|2 weeks)\b", re.I)
CURRENT = re.compile(r"(?:最近|近期|近来)(?!\s*(?:[一二三四五六七八九十两\d]|一个|[天周月季年]))|\b(?:lately|recently)\b", re.I)
DAY_CHECK = re.compile(
    r"(?:是不是|会不会|是)?(?:只是|只有|仅有)?(?:某一天|某天|单日|一天)(?:的)?(?:异常|造成的|造成|导致的|影响)?"
    r"(?:[，,、 ]*还是(?:每天都在跌|持续下滑|持续下降|持续的|每天都这样))?"
    r"|是?偶发还是持续的?|(?:每天都在跌|每天都这样)(?:吗)?"
    r"|(?:was (?:it|that) |is (?:it|that) )?(?:just )?(?:one day|a single day|a one.off)(?: or persistent)?",
    re.I)
FOLLOW = re.compile(r"为什么|为何|原因|依据|证据|细节|怎么做|改善|怎么办|优先|建议|下一步|"
                    r"\b(?:why|explain|drivers?|evidence|next step|actions?|what should|prioriti[zs]e)\b", re.I)
LIMIT = re.compile(r"毛利|成本价|客单价|每单|获客|门店|渠道|客户|转化|单价最高|未来|季度|同比|环比|第[一二三四五六七八九十\d]+|"
                   r"上[个周月年]|上旬|中旬|下旬|昨天|今天|昨日|今日|周末|周一|周日|工作日|日期|近[一二三四五六七八九十两\d]+|"
                   r"\b(?:shop|region|category|segment|channel|discount|customer|forecast|margin|conversion|"
                   r"today|yesterday|weekends?|weekdays?|yoy|mom|seasonality|top\s*\d+)\b", re.I)


def static_rank(text):
    rank = re.search(r"最高|最低|最畅销|最赚钱|最受欢迎|卖得最[多好]|\b(?:highest|lowest|most (?:profitable|popular)|best seller)\b",
                     text, re.I)
    return bool(rank and not (DOWN.search(text) or UP.search(text)))


def request(text, prior):
    """Only consume a named diagnostic or a verified follow-up on that branch."""
    previous = (prior or {}).get("focus") or {}
    if static_rank(text):
        return False
    return bool(OPEN.search(text) or previous.get("pulse"))


def _format(value):
    return format(value, ".2f" if value == value.quantize(D(".01")) else "f")


def _delta(value):
    return ("+" if value > 0 else "") + _format(value)


def _label(metric, value, currency):
    return amount(metric, _format(value), currency)


def _panel(metric, entries, up):
    rows = []
    for name, count, base, target in entries:
        a, b = D(base), D(target)
        rows.append([name, _format(b - a), count, _format(a), _format(b)])
    rows.sort(key=lambda row: D(row[1]), reverse=up)
    return dict(metric=metric, by="item", groups=len(rows), rows=rows,
                value=_format(sum(D(row[1]) for row in rows)), change="up" if up else "down")


def _explain(name, panels, metric):
    """Decompose a single candidate in the selected window. Avoid a zero denominator."""
    values = {p["metric"]: next([D(r[3]), D(r[4])] for r in p["rows"] if r[0] == name) for p in panels}
    base, end = values["sales"]
    effects = []
    cost_change = None
    if metric == "profit":
        before, after = values["profit"]
        cost_change = end - after - (base - before)
        effects.append([f"Margin check · {name} sales changed by {_delta(end-base)}. Costs changed by "
                        f"{_delta(cost_change)}. Estimated profit changed by {_delta(after-before)}.",
                        f"利润核算 · {name} 销售额变化 {_delta(end-base)}，成本变化 {_delta(cost_change)}，"
                        f"相减得推算利润变化 {_delta(after-before)}。"])
    if "units" in values:
        a, b = values["units"]
        if a > 0 and b > 0 and min(base, end) >= 0:
            # Keep a residual for rounding so the displayed pair reconciles.
            q = ((b - a) * base / a).quantize(D(".01"), rounding=ROUND_HALF_UP)
            p = end - base - q
            effects.append([f"Sales bridge · {name} units moved from {_format(a)} to {_format(b)}. "
                            f"At the previous average price, volume accounts for ≈{_delta(q)}. "
                            f"The price remainder is ≈{_delta(p)}. These are arithmetic effects only.",
                            f"量价拆解 · {name} 销量从 {_format(a)} 变为 {_format(b)}。按前期均价计算，"
                            f"销量变化对应约 {_delta(q)}，余下均价差异约 {_delta(p)}。仅为算术拆解，不能确定因果。"])
            if cost_change is not None and cost_change > 0 and cost_change >= abs(end-base):
                return effects, ["Reconcile purchasing and fulfilment charges for this product first.",
                                 "先核对这款商品的采购与履约费用。"]
            if metric != "units" and abs(p) > abs(q):
                return effects, ["Verify discount dates and product mix before any price test.",
                                 "先核对折扣生效日和商品组合，再决定是否小范围试价。"]
        else:
            effects.append(["Sales bridge · Nonpositive volume or negative sales. Check returns and zero-sale days before attributing changes.",
                            "量价拆解 · 存在非正销量或负销售额，请先核实退货及零销量日。"])
    return effects, ["Check stockouts, traffic and promotion timing against the same weekdays.",
                     "先按相同星期核对缺货、流量和促销记录。"]


def _gap(source, metric):
    panel = next((p for p in candidate_panels(source) if p["by"] == "item" and p["metric"] == metric), None)
    check(usable(panel), "live_fields")
    note = ["A comparable change cannot be verified. The chart shows imported totals only.",
            "缺少可比记录，不能判断升降。图表仅展示导入范围内的合计。"]
    tip = ["Next check · Provide the same products for 14 consecutive days or two matching observations in adjacent months. Missing days are not zero.",
           "先补齐相同商品连续 14 天的记录，或相邻月份同日的两次观测。缺日不能按零计算。"]
    return [panel], [note, tip]


def normalized(text):
    """Consume only the two supported recent windows. Keep all other restrictions."""
    if DAY_CHECK.fullmatch(text.strip(" ?？。.！!")):
        return "为什么？"
    return CURRENT.sub("", RECENT.sub(" ", text))


def review(result, text, prior, rescope, *, proposal=None, prepared=None):
    from .decision import prepare, criteria, DIMS, UNSUPPORTED, _UNSUPPORTED_DECISION, _SPECIALIST, POPULAR, WHY, DIRECTION
    from .model_access import guard_question

    guard_question(text)
    check_basis(result, text)
    check(len(text) <= 240, "live_limit")
    check(not re.search(r"[\n;；]|^\s*\d+[.、)]", text), "live_ambiguous")
    online = proposal is not None
    task = proposal["task"] if online else None
    if online:
        check(task in ("pulse", "refine", "stability"), "live_plan")
        check(not static_rank(text) and not DIRECTION.search(text), "live_ambiguous")
        check(not _SPECIALIST.search(text) and not POPULAR.search(text), "live_metric")
    daily = task == "stability" or DAY_CHECK.fullmatch(text.strip(" ?？。.！!")) is not None
    if daily:
        check(prior and prior.get("focus", {}).get("subject") is True, "live_ambiguous")
        check(prior["focus"].get("pulse") == "fortnight", "live_filter")
    weekly = bool(RECENT.search(text))
    bound = normalized(text)
    source, filters, changed, remaining = prepared or prepare(result, bound, prior, rescope, local=not online)
    check(not oversized_items(source), "live_groups")
    check_scope(source, remaining)
    check(not UNBOUND.search(remaining) and not LIMIT.search(remaining), "live_filter")
    check(not any(re.search(p, remaining, re.I) for k, p in DIMS.items() if k != "item"), "live_ambiguous")
    check(not UNSUPPORTED.search(remaining) and not _UNSUPPORTED_DECISION.search(remaining), "live_metric")
    known = criteria(remaining)
    if not known and re.search(r"\bsales\b|营业额", remaining, re.I):
        known = ["sales"]
    check(task == "pulse" or daily or OPEN.search(remaining) or FOLLOW.search(remaining) or known or changed
          or (task == "refine" and proposal["metric"] != "none"), "live_ambiguous")
    check(set(known) <= {"units", "profit", "sales"}, "live_metric")
    prev = (prior or {}).get("focus") or {}
    revisit = bool(prev.get("pulse"))
    selected = proposal["metric"] if online and proposal["metric"] != "none" else None
    if daily:
        check(not changed and not weekly and not known and not selected, "live_ambiguous")
    if selected and known:
        check(selected == known[0], "live_metric")
    # A request for evidence or a scope-only edit must not silently replace
    # the parent objective with a model default.
    if online and revisit and not known and (changed or WHY.search(remaining)):
        check(not selected or selected == prev["metric"], "live_metric")
        check(task != "pulse" or proposal["order"] == prev["order"], "live_ambiguous")
    metric = known[0] if known else selected or (prev["metric"] if revisit else "sales")
    check(metric in {"sales", "units", "profit"}, "live_metric")
    direction = proposal["order"] if task == "pulse" else prev.get("order") if revisit else None
    up = bool(UP.search(remaining)) or bool(direction == "high" and not DOWN.search(remaining))
    check(not (UP.search(remaining) and DOWN.search(remaining)), "live_ambiguous")
    if metric == "profit" or "profit" in known:
        if issue := cost_blocker(source):
            raise Stop(issue)
        check(not source["issues"].get("refund_basis"), "refund_basis")
    recent = source.get("recent")
    weekly = weekly or bool(revisit and prev.get("weekly") and not changed)
    if weekly and recent and recent["mode"] != "fortnight":
        recent = None
    scope = describe(filters) or ["Imported data", "导入数据"]
    # Compare only the cohort present on every date of both windows. A
    # full-history ranking still requires the original date-alignment guard.
    limits = limits_for(source, "period" if recent else "item")
    if recent and (outside := recent.get("outside")):
        limits.append([f"{outside} products have no records in either period. Check availability before acting.",
                       f"{outside} 款商品在两个时段均无记录，未计入比较。请先核实是否仍在售。"])
    subject = False
    daily_check = None
    if not recent:
        panels, notes = _gap(source, metric)
    else:
        dates = recent["dates"]
        n = len(dates) // 2
        span = lambda ds: ds[0] if len(ds) == 1 else f"{ds[0]} – {ds[-1]}"
        windows = span(dates[:n]) + " → " + span(dates[n:])
        scope = [s + " · " + windows for s in scope]
        entries = dict(recent["metrics"])
        if cost_blocker(source) or source["issues"].get("refund_basis"):
            entries.pop("profit", None)
        check(metric in entries and set(known) <= entries.keys(), "live_metric")
        with localcontext() as ctx:
            ctx.prec = 320
            panels = [_panel(key, entries[key], up) for key in dict.fromkeys([metric, *entries])]
            notes, subject = _findings(panels, source, up, recent["mode"], limits)
            daily_check = None
            if subject and recent["mode"] == "fortnight":
                daily_check = _weekday_check(panels[0], recent, up)
            if daily:
                check(daily_check, "live_filter")
            if daily_check:
                evidence, fragile = daily_check
                if daily:
                    notes[0] = [v.split(" · ", 1)[-1] for v in evidence]
                else:
                    notes.append(evidence)
                if fragile and not limits and not any(source["issues"].values()):
                    notes[1] = ["Next check · Reconcile that date against stockouts, campaigns and posting delays "
                                "before changing prices or replenishment.",
                                "先核对该日断货、活动与延迟入账记录，再决定是否调整价格或补货。"]
            if revisit and subject and not daily and re.search(r"为什么|怎么得出|原因|依据|拆解|why|evidence|explain", remaining, re.I):
                notes.append(_verify(panels[0]))
    notes.extend(limits)
    focus = dict(by="item", metric=metric, order="high" if up else "low", followup=bool(prior),
                 local=not online, pulse=recent["mode"] if recent else "gap", subject=subject, scope=scope,
                 weekly=weekly, paired=bool(daily_check), can_exclude=subject and "item" not in filters and panels[0]["groups"] > 1)
    report = dict(topic="comparison", focus=focus, context=dict(topic="comparison", filters=filters, decision=False),
                insights=notes, inquiry=notes[:2], ranking_limits=limits, panels=panels,
                **{k: source[k] for k in ("currency", "sources", "rows", "links", "issues")})
    return bound_report(report, orders={p["metric"]: focus["order"] for p in panels} if recent else {})


def _weekday_check(panel, recent, up):
    """Remove the most extreme paired weekday and reconcile the six others."""
    name, delta = panel["rows"][0][:2]
    values = recent.get("weekdays", {}).get(panel["metric"], {}).get(name)
    if not values:
        return None
    changes = [D(v) for v in values]
    check(len(changes) == 7 and sum(changes) == D(delta), "changed")
    extreme = (max if up else min)(changes)
    count = sum(v > 0 if up else v < 0 for v in changes)
    rest = D(delta) - extreme
    fragile = rest <= 0 if up else rest >= 0
    direction, cn = ("increased", "上升") if up else ("decreased", "下降")
    when = recent["dates"][changes.index(extreme)+7] if changes.count(extreme) == 1 else None
    peak = when or "Tied days"
    zh_peak = when or "多日并列"
    en, zh = METRICS[panel["metric"]]
    return [f"Weekday check · {name} {en} {direction} on {count} of 7 matched weekdays. "
            f"{peak} ({_delta(extreme)}). Excluding one such pair leaves {_delta(rest)} over six days.",
            f"同星期复核 · {name} 的{zh}在 7 组同星期对比中有 {count} 组{cn}。"
            f"最大同向变化为 {zh_peak}（{_delta(extreme)}），剔除其中一组后其余六组合计 {_delta(rest)}。"], fragile


def _verify(panel):
    """An arithmetic sensitivity check on the verified cohort, never a causal estimate."""
    name, _, _, a, b = panel["rows"][0]
    others = [D(r[1]) for r in panel["rows"][1:]]
    if not others:
        return [f"Recheck · {name} changed by {_delta(D(b)-D(a))} ({b} − {a}). No other item in scope.",
                f"复核 · {name} 的差额是 {_delta(D(b)-D(a))}（{b} − {a}）。范围内没有其他商品。"]
    residual = sum(others)
    return [f"Recheck · {name} changed by {_delta(D(b)-D(a))} ({b} − {a}). The other {len(others)} "
            f"products together changed by {_delta(residual)}. This isolates a contribution, not a cause.",
            f"复核 · {name} 的差额是 {_delta(D(b)-D(a))}（{b} − {a}）。"
            f"其余 {len(others)} 款商品合计变化 {_delta(residual)}。这只说明变动构成，不能确定原因。"]


def _findings(panels, source, up, mode, limits):
    first, *others = panels
    metric, rows = first["metric"], first["rows"]
    en, zh = METRICS[metric]
    currency = source["currency"]
    a, b = (sum(D(r[pos]) for r in rows) for pos in (3, 4))
    negative = sum(min(D(r[1]), D(0)) for r in rows)
    positive = sum(max(D(r[1]), D(0)) for r in rows)
    check(positive + negative == b - a, "changed")
    lead = D(rows[0][1])
    matches = [r[0] for r in rows if D(r[1]) == lead] if (lead > 0 if up else lead < 0) else []
    label = ", ".join(matches[:3]) + (f" (+{len(matches)-3})" if len(matches) > 3 else "")
    word, cn = ("increase", "增量") if up else ("decrease", "减少额")
    top = (f"Largest {word} · {label} ({_delta(lead)})." if matches
           else "No product recorded an increase." if up else "No product recorded a decrease.")
    top_zh = (f"{cn}最大的是 {label}（{_delta(lead)}）。" if matches
              else "没有商品出现增长。" if up else "没有商品出现下降。")
    notes = [[f"{en.capitalize()} moved from {_label(metric,a,currency)} to {_label(metric,b,currency)} "
              f"({_delta(b-a)}). {top}",
              f"{zh}从 {_label(metric,a,currency)} 变为 {_label(metric,b,currency)}（{_delta(b-a)}）。{top_zh}"]]
    if mode == "snapshot":
        notes[0][0] = "Two observed dates only, not full months. " + notes[0][0]
        notes[0][1] = "仅比较两个观测日，不能推断整月表现。" + notes[0][1]
    notes.append([f"Reconciliation · Products checked {len(rows)}. Decreases {_delta(negative)}, increases {_delta(positive)}.",
                  f"变动核对 · {len(rows)} 款商品，下降合计 {_delta(negative)}，增长合计 {_delta(positive)}。"])
    # A gain in one measure can obscure a loss in another. Name the
    # conflicting product only after checking the exact same two periods.
    divergence = None
    if metric == "sales" and any(p["metric"] == "profit" for p in others):
        profits = {r[0]: D(r[1]) for p in others if p["metric"] == "profit" for r in p["rows"]}
        conflicts = [(profits[r[0]], r[0], D(r[1])) for r in rows if D(r[1]) > 0 and profits[r[0]] < 0]
        if conflicts:
            profit, name, sales = min(conflicts)
            divergence = [f"{name} recorded higher sales ({_delta(sales)}) but lower estimated profit ({_delta(profit)}). "
                          "Check cost and discount changes before expanding.",
                          f"{name} 销售额上升（{_delta(sales)}），但推算利润下降（{_delta(profit)}）。"
                          "扩大投入前请对照成本和折扣变化。"]
    if others:
        add = [(METRICS[p["metric"]], _delta(D(p["value"]))) for p in others]
        notes.append(["Cross-check · " + ", ".join(k[0]+" "+v for k,v in add) + ".",
                      "同步核对 · " + "，".join(k[1]+" "+v for k,v in add) + "。"])
    if len(matches) == 1:
        effects, advice = _explain(matches[0], panels, metric)
        notes.extend(effects)
    elif matches:
        advice = ["The change is tied. Compare each item before selecting one.", "出现并列，请逐项核对后再选定商品。"]
    elif not positive and not negative:
        advice = ["No product changed on this measure. Recheck after the next seven days of data.",
                  "本指标在各商品上均无变化，建议补入未来七天数据后复查。"]
    else:
        advice = ["Verify the opposite direction and look for offsetting changes.", "建议反向核查，确认是否有其他指标出现变化。"]
    if divergence:
        notes.append(["Trade-off · "+divergence[0], "目标冲突 · "+divergence[1]])
        if not matches:
            advice = ["Check the product with opposing changes in sales and estimated profit first.",
                      "优先核对销售额与推算利润走势相反的商品。"]
    if limits or any(source["issues"].get(k) for k in ("price_gap", "cost_gap", "volume_gap", "cached")):
        advice = ["Reconcile flagged inputs before acting on these observed changes.", "先复核数据检查中标出的差异或缺失，再决定行动。"]
    elif mode == "snapshot":
        advice = ["Confirm the reporting grain and full coverage for both dates before acting.",
                  "先确认每行代表单日还是整月，并核实两个观测日的覆盖范围。"]
    notes.insert(1, ["Next check · "+advice[0], advice[1]])
    return notes, len(matches) == 1
