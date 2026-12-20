"""One-lag supervised regressors. Each forecast uses only its own fitted history."""
from decimal import Decimal as D
from .reader import check


def predict(series, steps):
    check(5 <= len(series) <= 240 and 1 <= steps <= 62, "clarify")
    pairs = sorted(zip(series[:-1], series[1:], strict=True))
    n = D(len(pairs))
    mean_x = sum(x for x, _ in pairs) / n
    mean_y = sum(y for _, y in pairs) / n
    variance = sum((x - mean_x) ** 2 for x, _ in pairs)
    slope = sum((x-mean_x)*(y-mean_y) for x, y in pairs) / variance if variance else D(0)

    # Minimize within-leaf squared error with a minimum support of two targets.
    total = sum(y for _, y in pairs)
    prefix = D(0)
    split = None
    for i, ((x, y), (next_x, _)) in enumerate(zip(pairs, pairs[1:]), 1):
        prefix += y
        if 2 <= i <= n-2 and x != next_x:
            left, right = prefix / i, (total-prefix) / (n-i)
            gain = i*(left-mean_y)**2 + (n-i)*(right-mean_y)**2
            if split is None or gain > split[0]:
                split = (gain, (x+next_x)/2, left, right)

    def neighbors(x):
        distance = sorted(abs(k-x) for k, _ in pairs)[2]
        ys = [v for k, v in pairs if abs(k-x) <= distance]
        return sum(ys) / len(ys)

    def stump(x):
        if split is None:
            return mean_y
        return split[2] if x <= split[1] else split[3]

    forecasts = {}
    maximum = max(series)
    for name, regressor in (("linear", lambda x: mean_y+slope*(x-mean_x)),
                            ("neighbors", neighbors), ("stump", stump)):
        x = series[-1]
        values = []
        for _ in range(steps):
            x = min(maximum, max(D(0), regressor(x)))
            values.append(x)
        forecasts[name] = values
    return forecasts


def paths(history, steps):
    # Keep positive and reversal components separate at every horizon.
    gross, returns = zip(*history)
    sales = predict(gross, steps)
    refunds = predict(returns, steps)
    for j in range(steps):
        reference = history[-1]
        row = {"carry": (*reference, reference[0]-reference[1])}
        for name, values in sales.items():
            g, r = values[j], refunds[name][j]
            row[name] = (g, r, g-r)
        yield row
