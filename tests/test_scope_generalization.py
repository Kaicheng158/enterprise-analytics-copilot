"""SG: an independent source oracle, with separate success and abstention gates."""

from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import outlook
from backend.local_tables.reader import Stop
from tests.test_scope_contract import HORIZON, ORDER, ZH, TICKET, lines, oracle, source, step, xml

ALL = (
    "Limit both computations to {}",
    "Please restrict every metric to the {} region",
    "Use only orders from {} for all results",
    "Both tasks must be limited to {}",
    "上述两项均只使用{}的数据",
    "以上结果都仅限于{}区域",
    "所有分析只包含{}地区",
    "把全部计算限定在{}市场",
)
FORECAST = (
    "Restrict this forecast to {}",
    "For the prediction, only use data from {}",
    "Limit the projection to {} orders",
    "Use {} only for the forecast",
    "这次预测仅使用{}地区的数据",
    "该预测只包含{}",
    "预测仅限于{}市场",
    "请将本次预测限定为{}区域",
)
BASKET = (
    "Limit average order value to {}",
    "For the order average, include only {}",
    "客单价仅使用{}地区",
    "仅平均订单金额只统计{}",
)
NAMES = [("Orchid", "East Cape", "Pine"), ("海岬", "雪峰", "绿洲"),
         ("Arc", "Delta Reach", "Arc North"), ("南湾", "南湾新区", "北岸")]


def sample(i):
    rows = lines(NAMES[i], i+4)
    # Independently vary the price and order weights, including returns.
    for j, r in enumerate(rows):
        r["price"] = str(int(r["price"])*(1+j%4))
    return rows


def pair(i):
    return [ZH,TICKET] if i%2 else [HORIZON,ORDER]


def selected(rows, name):
    return [r for r in rows if r["group"] == name]


class ScopeGeneralization(TestCase):
    def check_pair(self, answer, forecast, orders, spy):
        self.assertEqual(len(answer["sections"]), 2)
        self.assertFalse(any(s["missing"] for s in answer["sections"]))
        reports = {s["report"]["topic"]:s["report"] for s in answer["sections"]}
        f, b = reports["outlook"], reports["orders"]
        monthly, _, _ = oracle(forecast)
        self.assertTrue(spy.called)
        self.assertEqual(list(map(tuple,spy.call_args.args[0])), [tuple(v[:2]) for _,v in sorted(monthly.items())[1:-1]])
        self.assertEqual(f["forecast"], [2023,2024])
        for j, metric in enumerate(("gross","returns")):
            panel = next(p for p in f["panels"] if p["metric"]==metric and p["by"]=="month")
            self.assertEqual([(r[0],Decimal(r[1]),r[2]) for r in panel["rows"]],
                             [(m,v[j],v[2]) for m,v in sorted(monthly.items())])
        _, n, value = oracle(orders)
        ticket = b["panels"][0]
        self.assertEqual((ticket["value"],ticket["rows"][0][2]), (value,n))
        pages = xml(answer)
        self.assertIn(value.encode(), pages)
        self.assertIn(b"OUTLOOK", pages)
        for report, subset in ((f,forecast),(b,orders)):
            self.assertEqual(report["rows"],len(subset))
            groups = {r["group"] for r in subset}
            if len(groups)==1:
                name = groups.pop()
                scope = report["scope"]
                self.assertEqual((scope["group"],scope["op"],scope["rows"]),(name,"include",len(subset)))
                self.assertIn(name.encode(),pages)
                if report is b:
                    self.assertEqual(scope["orders"],n)
            else:
                self.assertFalse(report.get("scope"))

    def matrix(self, pool):
        for i in range(4):
            rows = sample(i)
            data = source(rows)
            for j, modifier in enumerate(pool):
                name = NAMES[i][(i+j)%3]
                tasks = pair(i)
                if i >= 2:
                    tasks.reverse()
                tasks.insert((i+j)%3,modifier.format(name))
                with self.subTest(i=i,j=j), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                    report = step(data, ("。",". ","\n","；")[i].join(tasks))
                    subset = selected(rows,name)
                    self.check_pair(report, rows if pool is BASKET else subset,
                                    rows if pool is FORECAST else subset, spy)

    def test_global(self):
        self.matrix(ALL)

    def test_forecast(self):
        self.matrix(FORECAST)

    def test_orders(self):
        self.matrix(BASKET)

    def test_independent(self):
        for i in range(4):
            rows = sample(i)
            first, second, _ = NAMES[i]
            query = "。".join(pair(i)+[FORECAST[i].format(first),BASKET[i].format(second)])
            with self.subTest(i=i), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                self.check_pair(step(source(rows),query),selected(rows,first),selected(rows,second),spy)

    def test_unknown_owner_or_global_conflict(self):
        data = source(sample(0))
        for instruction in ("Only Pine", "仅限于Orchid地区", "Limit one of these to Pine",
                            "Do not restrict all calculations to Pine", "以上均只包含未知地区",
                            "Limit both tasks to Pine or Orchid", "Limit both to Pine. Limit both to Orchid",
                            "所有计算仅限于Pine。全部计算排除Pine"):
            with self.subTest(rule=instruction), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                with self.assertRaises(Stop) as exc:
                    step(data,". ".join(pair(0)+[instruction]))
                self.assertEqual(str(exc.exception),"clarify")
                self.assertFalse(spy.called)

    def test_only_affected_goal_stops(self):
        rows = sample(0)
        data = source(rows)
        for index, rule in enumerate(("Restrict the forecast to Unknown", "该预测仅使用未知地区",
                                      "Limit this prediction to Pine or Orchid",
                                      "限制本次预测只使用Pine或Orchid地区",
                                      "Limit this forecast to Pine. Restrict the forecast to Orchid",
                                      "Limit average order value to Unknown",
                                      "客单价只统计未知地区", "客单价仅限于Pine或Orchid地区")):
            with self.subTest(index=index), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                blocked = int(index>=5)
                reply = step(data,"。".join(pair(0)+[rule]))
                self.assertEqual(reply["sections"][blocked]["missing"],["scope"])
                self.assertIsNone(reply["sections"][blocked]["report"])
                kept = reply["sections"][1-blocked]["report"]
                self.assertEqual(kept["rows"],len(rows))
                self.assertEqual(spy.called,bool(blocked))
                self.assertNotIn(b"ORDERS" if blocked else b"OUTLOOK",xml(reply))
                if not blocked:
                    self.assertEqual(kept["panels"][0]["value"],oracle(rows)[2])
                spy.reset_mock()
                fix = ("Instead limit average order value to Pine" if blocked else "改为本次预测仅使用Pine地区")
                fixed = step(data,fix,reply)
                self.assertEqual(fixed["sections"][1-blocked],reply["sections"][1-blocked])
                self.assertEqual(spy.called,not blocked)
                self.assertEqual(fixed["sections"][blocked]["report"]["rows"],len(selected(rows,"Pine")))

    def test_corrections(self):
        for i in (0,1):
            a,b,c = NAMES[i]
            rows = sample(i)
            data = source(rows)
            with self.subTest(i=i), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                start = step(data,"。".join(pair(i)))
                local = step(data,FORECAST[4*i].format(a),start)
                self.check_pair(local,selected(rows,a),rows,spy)
                snapshot = xml(local)
                spy.reset_mock()
                both = step(data,"改为"+ALL[4+i].format(b),local)
                self.check_pair(both,selected(rows,b),selected(rows,b),spy)
                spy.reset_mock()
                with self.assertRaises(Stop):
                    step(data,ALL[i].format(c),both)
                self.assertFalse(spy.called)
                restored = step(data,"Instead "+ALL[i].format(c),both)
                self.check_pair(restored,selected(rows,c),selected(rows,c),spy)
                self.assertEqual(xml(local),snapshot)
                blocked = step(data,"#1 Use a proprietary method",restored)
                self.assertIsNone(blocked["sections"][0]["report"])
                self.assertEqual(blocked["sections"][1],restored["sections"][1])
