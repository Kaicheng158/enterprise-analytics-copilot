"""Local method advice, separate from executing a forecast or fitting new models."""
from decimal import Decimal
from .dialogue import reference
import re
import unicodedata


VERSION = "forecast-method-v1"
_MODELS = re.compile(r"(?<![a-z0-9_])(?:prophet|s?arima[x]?|ets|xgboost|lstm|lightgbm|random forest|holt[ -]?winters)(?![a-z0-9_])|"
                     r"指数平滑|随机森林|移动平均|线性回归|机器学习|深度学习", re.I)
_FORECAST = re.compile(r"预测|预估|预报|\b(?:forecast(?:s|ing)?|predict(?:s|ion|ions|ing)?|projections?)\b")
_METHOD = re.compile(r"算法|模型|方法|回测|准确|精准|可靠|最准|更准|误差|选型|怎么选|"
                     r"\b(?:models?|algorithms?|methods?|accuracy|accurate|backtest\w*|errors?)\b")
_ADVICE = re.compile(r"还是|怎么|怎样|什么|哪|如何|能否|是否|合适|适合|推荐|建议|准|选|比较好|更好|最好|靠谱|可靠|"
                     r"\b(?:how|what|which|(?:would|should) (?:i|we|you)|best|better|recommend(?:ed|s|ation|ations)?|accurate|choose|suitable)\b")
_NET = re.compile(r"净(?:销售额?|交易额|收入|额|营收)|\bnet\b")
_GROSS = re.compile(r"正向销售额?|销售总额|毛销售额|\bgross\b")
_SALES = re.compile(r"销售额?|营业额|收入|营收|交易额|(?<![a-z0-9_])(?:sales|revenue|gmv)(?![a-z0-9_])")
_SHORT = re.compile(r"短期|短线|(?:28|二十八)天|(?:4|四)周|\b(?:short[ -]term|28[ -]days?|four weeks?)\b")
_TWO = re.compile(r"(?:二十四|24)\s*个?月|(?:两|二|2)\s*年|\b(?:(?:two|2)[ -]years?|24[ -]months?)\b")
_VALIDATE = re.compile(r"验证|评估|回测|误差|检验|(?<![a-z0-9_])(?:test|validate|verify|validation|evaluat\w*|backtest\w*|errors?|mae|wape)(?![a-z0-9_])")
_WHY = re.compile(r"为什么|原因|依据|解释|\bwhy\b")
_SEASON = re.compile(r"季节性?|周期性|\bseason\w*\b")
# Unknown qualifiers, named entities or additional requests belong to the main
# resolver. Never erase an unparsed filter then score the whole workbook.
_STEMS = re.compile(
    r"告诉|知道|使用|基于|结合|针对|目前|现有|这张表|这张|这组|业务|情况|能否|帮我|给出|一些|建议|比较合适|您|"
    r"你觉得|你认为|觉得|认为|才能|没有|有没有|一点|不考虑|更适合|意思|含义|后|地|说的|具体|例如|解释一下|比较好|"
    r"明年|稳妥|准度|原理|原因|不用|结果|怎么样|采用|推荐|这个|一下|更高|更低|最低|好用|适不适合|预测|预估|预报|模型|算法|方法|应该|未来|之后|接下来|往后|长期|短期|远期|历史|销售|收入|"
    r"有什么|如何|什么|为什么|怎么|怎样|可靠|如果|想要|用来|进行|适合|合适|最好|更好|比较|"
    r"准确|精确|精准|靠谱|合不合适|推荐|建议|理由|依据|解释|需要|能否|是否|选择|更换|"
    r"请问|请教|根据|这份|数据|分析|效果|了解|提高|提升|的话|我们|帮忙|一下|那个|这个|"
    r"还是|或者|试试|可以|不错|适用|能不能|能用|合用|准确度|误差|回测|验证|季节性|"
    r"[想若高样的用我你他它那这请按来做呢吗呀么啊吧好看说对把帮会有能问要该给下种个些一更最哪何选和或比换成改准得度率性了又再在去可将是]"
    r"|\b(?:i|we|you|my|our|it|this|that|do|does|doesn|is|are|be|to|on|the|for|of|a|an|"
    r"next|coming|future|over|ahead|long|term|use|using|used|work|give|and|or|vs|versus|"
    r"can|could|would|should|please|help|me|choose|recommend(?:ed|s|ation|ations)?|select|change|switch|"
    r"not|accuracy|accurate|accurately|most|more|best|better|appropriate|suitable|reliable|"
    r"what|which|how|why|about|with|explain|mean|means|difference|between|data|dataset|based|these|results?|compare|performance|"
    r"models?|methods?|algorithms?|improve|in|will|from|make|sense|than|out|instead|there)\b"
    r"|[\s.?!,。、，\-]")
_METHODS = {"last": ("previous day", "前一日"), "mean7": ("seven-day mean", "近7日均值"),
            "week": ("same weekday last week", "上周同一天"), "weekday8": ("eight-week weekday mean", "近8周同星期均值")}


_HORIZONS = {
    "short": _SHORT,
    "two": _TWO,
    "year": re.compile(r"明年|(?:一|1)\s*年|(?:十二|12)\s*个?月|\b(?:(?:one|1|next)[ -]year|12[ -]months?)\b"),
    "quarter": re.compile(r"(?:三|3)\s*个?月|\b(?:three|3)[ -]months?\b"),
}
_HOW = re.compile(r"怎么做|如何做|怎样做|\bhow (?:do|can|would) (?:i|we|you) do (?:it|that)\b")
_SWITCH = re.compile(r"换|改|那|呢|\b(?:switch|change|about|instead)\b")
_EXECUTE = re.compile(r"(?:使用|用|选择|采用)(?:最(?:好|准确|合适|可靠|准)的?)?(?:算法|模型|方法)(?:来)?预测|"
                      r"\b(?:use|apply) (?:the )?(?:best|most accurate) (?:algorithm|method|model) to (?:forecast|predict)\b")


def is_guidance(report):
    return isinstance(report, dict) and report.get("topic") == "forecast" and report.get("guidance") == VERSION


def is_method_question(text):
    """Broad routing guard. A specific target outside our grammar must not silently become a ranking."""
    t = unicodedata.normalize("NFKC", text).casefold().strip()
    directive = _EXECUTE.search(t) or re.search(
        r"准确地?预测|精准地?预测|(?:用|按|采用).{0,16}(?:推荐|最好|最准确|最准).{0,15}预测|"
        r"\b(?:give me|provide|generate|produce|make|run|use|apply)\b.{0,45}\b(?:forecast|predict)\b", t)
    if directive and not re.search(r"什么|哪|如何|怎样|怎么|\b(?:what|which|how|should i)\b", t):
        return False
    if _SALES.search(t) and _FORECAST.search(t) and re.search(
            r"(?:怎么|如何|怎样)(?:来|去)?预测|有什么(?:好的?)?建议|"
            r"\b(?:what (?:would|do) you recommend|how (?:(?:can|do|should) (?:i|we) |to )?(?:forecast|predict))\b", t):
        return True
    return bool((_FORECAST.search(t) or _SALES.search(t) and
                 (any(rx.search(t) for rx in _HORIZONS.values()) or _MODELS.search(t)))
                and (_METHOD.search(t) or _MODELS.search(t)) and _ADVICE.search(t))


def method_intent(text, prior):
    t = unicodedata.normalize("NFKC", text).casefold().strip()
    if not t or len(t) > 240 or "\n" in t:
        return None
    adv = is_guidance(prior)
    if adv:
        t = re.sub(reference("method"), "method", t)
    old = ((prior.get("context") or {}).get("forecast_guidance") or {}) if adv else {}
    named = list(dict.fromkeys(m[0] for m in _MODELS.finditer(t)))
    explicit = _FORECAST.search(t)
    metric = "net" if _NET.search(t) else "gross" if _GROSS.search(t) else "sales" if _SALES.search(t) else None
    if re.search(r"\b(?:for|in|from|of|about)\s+(?:a|i|in|it|us|is|be|by|no|me|my|do|to|we)\s*(?:[?.!,]|$)", t):
        return None
    if len(_SALES.findall(t)) > 1 or (_NET.search(t) and _GROSS.search(t)):
        return None
    horizons = [h for h, rx in _HORIZONS.items() if rx.search(t)]
    if len(horizons) > 1 or len(named) > 2:
        return None
    follow_up = adv and not explicit and (
        named or _WHY.search(t) or _SEASON.search(t) or _VALIDATE.search(t)
        or horizons or (metric and _SWITCH.search(t)) or _METHOD.search(t) or _HOW.search(t)
        or re.search(r"推荐哪|哪种|哪个更好|哪一个|怎么选", t)
    )
    if not is_method_question(t) and not follow_up:
        return None
    # Preserve word boundaries during stripping, including English model names.
    rest = t
    for token in (*_HORIZONS.values(), _NET, _GROSS, _SALES, _MODELS, _FORECAST, _SEASON, _VALIDATE):
        rest = token.sub(" ", rest)
    if _STEMS.sub("", rest):
        return None
    definition = re.search(r"(?<![a-z0-9_])(?:mae|wape)(?![a-z0-9_])", t)
    return dict(metric=metric or old.get("metric", "sales"),
                horizon=horizons[0] if horizons else old.get("horizon", "unspecified"),
                question="definition" if definition else "model" if named else "season" if _SEASON.search(t) else "why" if _WHY.search(t)
                else "test" if _VALIDATE.search(t) or _HOW.search(t) else "choice",
                named=named[:2])


def _evidence(panels, metric):
    """Precomputed forward blocks only. Require the same common evaluation days."""
    mae, wape = [panels.get((prefix + metric, "method")) for prefix in ("mae_", "wape_")]
    if not (mae and wape):
        return [], None
    if any(p["groups"] != 4 or len(p["rows"]) != 4 or {r[0] for r in p["rows"]} != _METHODS.keys()
           for p in (mae, wape)):
        return [], None
    n = mae["rows"][0][2]
    if not 1 <= n <= 84 or any(r[2] != n for p in (mae, wape) for r in p["rows"]):
        return [], None
    if any(r[1] is None for r in mae["rows"]) or len({r[4] for r in wape["rows"]}) != 1:
        return [], None
    score = min(Decimal(r[1]) for r in mae["rows"])
    best = [r[0] for r in mae["rows"] if Decimal(r[1]) == score]
    tied = len(best) > 1
    en, zh = ("Multiple methods tied", "多种方法并列") if tied else _METHODS[best[0]]
    pct = {r[0]: r[1] for r in wape["rows"]}
    show = all(x is not None for x in pct.values())
    extra = f" · WAPE {pct[best[0]]}%" if show and not tied else ""
    return ([mae, wape] if show else [mae]), [
        f"28-day checks · {en} had the lowest daily MAE at {score}{extra} across {n} comparable days out of 84.",
        f"28 天回测 · {zh}的日均绝对误差最低，为 {score}{extra}。3 段共 84 天中有 {n} 天可比较。"]


def guidance(result, text, prior_report=None):
    """Answer a method question only. All labels and numbers come from local, checked results."""
    intent = method_intent(text, prior_report)
    from .dialogue import Dialogue
    return Dialogue.recover(prior_report).advice(result, intent) if intent else None


def validation_steps():
    return ["Validation · Train on earlier months, predict the next window, then move the cutoff forward. Compare MAE and WAPE on identical dates. Lower is better.",
            "验证方法 · 只用较早月份训练，预测下一段，再逐次向前移动截止日。同日期、同口径比较 MAE 和 WAPE，误差越低越好。"]


def build_guidance(result, intent):
    panels = {(p["metric"], p["by"]): p for p in result["panels"]}
    metric = intent["metric"]
    basis, label = {"gross": ("positive sales before reversals", "正向销售额，未扣冲销"),
                    "net": ("net amount after reversals", "扣除冲销后的净交易额"),
                    "sales": ("reported sales", "按表中销售额")}[metric]
    month = panels.get((metric, "month"))
    months = sorted({r[0] for r in month["rows"] if r[1] is not None}) if month else []
    evidence, short = _evidence(panels, metric) if months else ([], None)
    if months:
        scope = [f"History · {basis}, {months[0]} to {months[-1]} ({len(months)} observed months). Check partial months before fitting.",
                 f"数据范围 · {label}，{months[0]} 至 {months[-1]} 有 {len(months)} 个月出现记录。建模前请核实缺日及首尾月份。"]
    else:
        scope = [f"Data needed · No dated series for {basis}. Supply dates and matching amounts before comparing accuracy.",
                 f"数据缺口 · 没有可核对的「{label}」时间序列。请补充日期和对应金额，再比较准确性。"]
    horizon = intent["horizon"]
    kind = intent["question"]
    if kind == "choice" and horizon == "two" and len(months) <= 24:
        advice = ["Start here · There is too little history to verify a two-year winner. Compare damped-trend exponential smoothing with the same month last year once more history is available.",
                  "建议 · 现有数据还不能验证哪个模型预测两年最准。建议先用去年同月的销售额作基准，再比较能逐步减弱近期涨跌影响的阻尼趋势指数平滑法。"]
    elif kind == "definition":
        advice = ["Error measures · MAE is the average absolute daily miss in source units. WAPE divides total absolute error by total absolute actuals. Lower is better.",
                  "误差怎么看 · MAE 表示每天平均预测偏差多少金额。WAPE 是每天绝对误差之和除以实际金额绝对值之和。两者越低越好，WAPE 不是准确率。"]
    elif kind == "model":
        names = " / ".join(n.upper() if n.isascii() else n for n in intent["named"])
        advice = [f"Candidate · {names} has no measured score here. Compare it with a seasonal baseline on the same future windows before choosing.",
                  f"模型选择 · {names} 可列为候选。这里没有它的实测误差，应在同一批留出期与季节基准比较。"]
        if any(name in {"xgboost", "lightgbm", "random forest", "机器学习", "随机森林"} for name in intent["named"]):
            advice = [f"Candidate · {names} needs lagged inputs and only features known at forecast time. No measured score here. Test it against the same month last year.",
                      f"模型选择 · {names} 可结合历史销量与已知促销计划。这里没有它的实测误差。回测时不能使用预测日之后才知道的实际价格或销量。"]
    elif kind == "test":
        advice = validation_steps()
    elif kind == "season":
        advice = ["Seasonality · Compare matching weekdays first. For annual seasonality compare the same month over several years and check promotion dates.",
                  "季节性 · 先检验同星期的规律。判断年度季节性要对照多个年份的同月数据，并核对促销日期。"]
    elif kind == "why":
        advice = (["Why · Compare last year's matching month for seasonality with a trend that tapers off. This tests whether recent growth is sustainable.",
                   "判断依据 · 去年同月可以对照季节性。阻尼趋势会逐渐减弱近期涨跌的影响，避免把短期增速直接延续两年。两者仍需同条件验证。"]
                  if horizon == "two" else
                  ["Why · Matching weekdays can capture weekly demand. Compare with recent averages on the same dates to check if that pattern holds.",
                   "判断依据 · 同星期几的需求可能相似。把同星期均值和近期均值放在同一批日期上回测，才能判断这条规律是否有用。"])
    elif horizon == "short":
        advice = ["Short term · Compare simple daily baselines on held-out dates. Check unusual orders before using the smallest error as a guide.",
                  "短期建议 · 先比较几种简单日预测的留出误差。核对异常大单后，再参考误差最低的方法。"]
    else:
        advice = ["Start here · Compare damped-trend exponential smoothing against the same month last year. Choose by errors on held-out months at the target horizon.",
                  "建议 · 先比较阻尼趋势指数平滑与去年同月值。按目标期限留出历史月份，选择在多次验证中误差更稳定的方法。"]
    if horizon == "two":
        next_step = (["Two years · With at most 24 observed months there is no room to both train and hold out 24 months. Add earlier history before choosing.",
                      "两年预测 · 现有月份不足以在训练后再留出 24 个月验证。请补充更早的历史数据，按不同截止日重复验证。"]
                     if len(months) <= 24 else
                     ["Two years · Reserve 24 consecutive months after training and repeat at different cutoffs. A 28-day test cannot establish the best two-year model.",
                      "两年预测 · 训练后需留出连续 24 个月，并更换截止日重复验证。28 天回测不能证明哪种方法预测两年最准。"])
    elif horizon in ("year", "quarter"):
        n = 12 if horizon == "year" else 3
        next_step = [f"Next · Hold out {n} consecutive months after training at multiple cutoffs. A 28-day test is too short to rank these models.",
                     f"下一步 · 在不同训练截止日后留出连续 {n} 个月验证。28 天的误差不能证明哪种方法预测 {n} 个月最准。"]
    else:
        next_step = ["Next · Compare at the intended horizon. Confirm whether missing dates reflect closures or incomplete imports. Do not fill them with zeros automatically.",
                     "下一步 · 按实际预测期限比较误差。先确认缺日是停业还是漏报，不要自动补零。"]
    if months and not short:
        short = ["Evidence · No matched daily backtest for this amount. Check the dates and the daily records before ranking methods.",
                 "验证条件 · 这项金额还没有可比较的日回测结果。请先核实日期与每日金额，暂不对算法排名。"]
    notes = [advice, scope] + ([short] if short else []) + [next_step]
    report = {k: result[k] for k in ("currency", "sources", "rows", "links", "issues")}
    if (metric, "item") in panels:
        report["resume_items"] = True
    return dict(report, guidance=VERSION, topic="forecast", panels=evidence, insights=notes,
                context=dict(topic="forecast", metric=metric, forecast_guidance=intent))
