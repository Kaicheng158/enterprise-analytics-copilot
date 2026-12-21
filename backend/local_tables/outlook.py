"""Calendar forecasts with pre-set methods, held-out contiguous blocks and no external calls."""

from decimal import Decimal as D
import re
from .engine import Cube
from .reader import check
from .periods import seq
from .lag import paths

METHODS = ("carry", "median3", "level", "damped")
METRICS = ("gross", "returns", "net")


def models(history, horizon):
    # Fit the two nonnegative components independently. Net always reconciles.
    check(len(history) >= 5, "clarify")

    def component(series):
        level = series[0]
        smooth = level
        trend = D(0)
        phi, alpha, beta = D(".85"), D(".35"), D(".15")
        for x in series[1:]:
            smooth = alpha * x + (1 - alpha) * smooth
            last = level
            level = alpha * x + (1 - alpha) * (level + phi * trend)
            trend = beta * (level - last) + (1 - beta) * phi * trend
        return (
            series[-1],
            sorted(series[-3:])[1],
            smooth,
            max(D(0), level + trend * phi * (1 - phi**horizon) / (1 - phi)),
        )

    a, b = map(component, zip(*history))
    return {method: (gross, loss, gross - loss) for method, gross, loss in zip(METHODS, a, b)}



def requested_models(text):
    # Illustrative alternatives never override a mandatory method or a filter.
    supervised = bool(re.search(r"\bsupervised\b|监督学习", text))
    if not supervised:
        return text, False
    text = re.sub(
        r"\(\s*(?:e\.?g\.?|for example|例如)[\s,:：]*(?:(?:s?arima|prophet|holt|winters|"
        r"linear regression|moving average|etc\.?|and|or|[ ,，、./-]))+\)", "", text)
    text, n = re.subn(
        r"\b(?:(?:at least )?(?:three|3) )?(?:different )?supervised (?:ml |machine learning |learning )?"
        r"(?:algorithms?|methods?|models?)(?: (?:at|of|by) (?:your|our) choice)?\b"
        r"|(?:至少)?(?:三|3)种(?:不同的?)?监督学习(?:模型|算法|方法)", "", text)
    check(n == 1, "clarify")
    text = re.sub(r"\b(?:company|make|a|of|using|use|your|analyze)\b|使用|比较", "", text)
    return text, True


def trajectory(history, steps, supervised):
    if supervised:
        yield from paths(history, steps)
    else:
        for horizon in range(1, steps+1):
            yield models(history, horizon)


FOLLOWUP = re.compile(
    r"(?:compare |对比|查看)?(?:backtests?|回测|预测误差|forecast errors?|未来情景|scenarios?)[?？]?", re.I)


def annual_inputs(text):
    """Validate the entire annual request before fitting any method."""
    check(re.search("forecast|预测", text), "clarify")
    text = re.sub(r"\busing (?:several|multiple) methods\b|使用多种方法", "", text)
    text, supervised = requested_models(text)
    ranges = list(
        re.finditer(
            r"(?<!\d)([12]\d{3})年?\s*(?:to|through|至|到|[-–—])\s*([12]\d{3})年?(?!\d)", text
        )
    )
    check(len(ranges) in (1, 2), "clarify")
    mark = re.search(r"forecast|预测", text)
    check(
        mark.end() <= ranges[-1].start() and (len(ranges) < 2 or ranges[0].end() <= mark.start()),
        "clarify",
    )
    rest = text
    for match in reversed(ranges):
        rest = rest[: match.start()] + " " + rest[match.end() :]
    rest = re.sub(
        r"(?<![a-z0-9_])(?:gmv|sales|revenue|trend|trends|and|from|for|in|forecast|compare|methods|the|to|annual|monthly)(?![a-z0-9_])|销售额?|交易额|趋势|并|多算法|对比|预测|和|按月|从|至|年|的|分析|[\s、,.，。?？]",
        "",
        rest,
    )
    check(not rest, "clarify")
    years = [int(v) for m in ranges for v in m.groups()]
    return years, supervised


def annual(result, text, previous):
    if (
        isinstance(previous, dict)
        and previous.get("annual")
        and FOLLOWUP.fullmatch(text)
    ):
        years = previous["annual"]
        supervised = previous.get("supervised", False)
        mode = "outlook" if re.search("情景|scenario", text) else "validation"
    else:
        if not re.search("forecast|预测", text) or not re.search(r"\d", text):
            return None
        check(not (isinstance(previous, dict) and previous.get("restricted")), "clarify")
        years, supervised = annual_inputs(text)
        mode = "annual"
    data = {}
    for month, _, values, n in result.get("cells", []):
        check("gross" in values and "returns" in values, "clarify")
        pair = data.setdefault(month, [D(0), D(0), 0])
        pair[0] += D(values["gross"])
        pair[1] += D(values["returns"])
        pair[2] += n
    check(data, "clarify")
    lo, hi = years[-2:]
    first, last = years[:2] if len(years) == 4 else (int(min(data)[:4]), int(max(data)[:4]))
    check(first <= last and lo == last + 1 and 0 <= hi - lo < 5, "clarify")
    months = sorted(m for m in data if first <= int(m[:4]) <= last)
    check(
        months
        and int(months[0][:4]) == first
        and int(months[-1][:4]) == last
        and months[-1] == max(data),
        "clarify",
    )
    origin = int(months[0][:4]) * 12 + int(months[0][-2:]) - 1
    check(len(months) >= 13 and months == seq(origin, len(months)), "clarify")
    observed, errors, future = Cube(), Cube(), Cube()
    for m in months:
        g, r, n = data[m]
        for metric, v in zip(METRICS, (g, r, g - r)):
            observed.put(metric, "month", m, v)
    hist = observed.rows()
    for p in hist:
        for row in p["rows"]:
            row[2] = data[row[0]][2]
    # Boundary months may be partial. Show both in history but use only interior months for fitting.
    training = [data[m][:2] for m in months[1:-1]]
    for cut in range(len(training) - 6, len(training), 2):
        for i, estimates in enumerate(trajectory(training[:cut], 2, supervised)):
            g, r = training[cut + i]
            for method, values in estimates.items():
                for key, actual, v in zip(METRICS, (g, r, g - r), values):
                    errors.put("mae_" + key, "method", method, abs(actual - v), 1)
                    errors.put("wape_" + key, "method", method, abs(actual - v) * 100, abs(actual))
    start = lo * 12
    offset = start - (origin + len(months) - 2)
    check(offset >= 1, "clarify")
    requested = seq(start, 12 * (hi - lo + 1))
    for step, estimates in enumerate(trajectory(training, offset + len(requested) - 1, supervised), 1):
        if step < offset:
            continue
        m = requested[step-offset]
        for method, values in estimates.items():
            for key, v in zip(METRICS, values):
                future.put("projection_" + method + "_" + key, "future", m, v)
    score, estimate = errors.rows(), future.rows()
    panels = {"annual": hist + score + estimate, "validation": score, "outlook": estimate}[mode]
    return dict(
        topic="outlook",
        context=dict(topic="outlook", annual=years, supervised=supervised, restricted=len(months) != len(data)),
        coverage=[months[0], months[-1], months[1], months[-2], months[-7], months[-2]],
        forecast=[lo, hi],
        panels=panels,
        **{k: result[k] for k in ("currency", "sources", "rows", "links", "issues")}
    )
