"""Cross-domain trajectories, weighted evidence and comparable forecast horizons."""

import unittest
from datetime import date, timedelta
from decimal import Decimal as D

from backend.local_tables.engine import Analysis, backtest
from backend.local_tables.plan import answer
from backend.local_tables.reader import Stop


class BusinessTests(unittest.TestCase):
    def finish(self, data):
        return dict(data.finish(), currency="¤")

    def test_margins_and_weighted_discount(self):
        data = Analysis()
        for item, units, off in (("P", 1, "0.5"), ("Q", 3, "0")):
            data.consume(
                dict(
                    date="2024-01-01",
                    item=item,
                    units=str(units),
                    list="20",
                    discount1=off,
                    expense1="7",
                )
            )
        r = self.finish(data)
        initial = answer(r, "交易额和利润趋势")
        response = answer(r, "按商品展开", initial["context"])
        self.assertEqual(
            sorted(p["value"] for p in response["panels"] if p["metric"] == "profit"), ["3.00", "39.00"]
        )
        self.assertEqual(
            next(
                p["value"]
                for p in answer(r, "折扣与成交价格")["panels"]
                if p["metric"] == "discount_pct"
            ),
            "12.50",
        )

    def test_missing_not_zero_and_market_mix(self):
        data = Analysis()
        for m, region, segment, amount in ((1, "L", "G", 30), (2, "M", "H", 10)):
            data.consume(
                dict(
                    date=f"2024-0{m}-01",
                    group=region,
                    segment=segment,
                    amount=str(amount),
                    category="R",
                    client=region,
                )
            )
        r = self.finish(data)
        a = answer(r, "客户分群")
        b = answer(r, "各期明细", a["context"])
        self.assertEqual([x[1] for x in b["panels"][0]["rows"]], ["30.00", None])
        c = answer(r, "地区收入构成")
        self.assertEqual(
            next(x for x in c["panels"] if x["metric"] == "share_pct")["rows"][0][1], "75.00"
        )
        self.assertTrue(any(x.get("series") == "mix" for x in c["panels"]))
        with self.assertRaises(Stop):
            answer(r, "按季度", a["context"])

    def test_multiple_scenarios(self):
        days = {date(2024, 1, 1) + timedelta(days=i): [D(10), D(4), D(6)] for i in range(200)}
        _, est = backtest(days)
        net = [p for p in est if p["metric"].startswith("scenario_") and p["metric"].endswith("_net")]
        self.assertEqual(len(net), 4)
        for p in net:
            self.assertEqual(len(p["rows"]), 24)
            for _, v, n, *_ in p["rows"]:
                self.assertEqual(D(v), 6 * n)

    def test_unbound_logistics_measure(self):
        data = Analysis()
        data.consume(dict(mode="S", inbound="16", units="2"))
        r = self.finish(data)
        for q in ("运输销售额", "运输关税", "运输利润", "运费和距离"):
            with self.subTest(q=q), self.assertRaises(Stop):
                answer(r, q)

    def test_unscoped_to_domain(self):
        data = Analysis()
        data.consume(dict(date="2025-01-01", amount="10", item="A", units="1", score="3"))
        r = self.finish(data)
        a = answer(r, "Sales trend")
        b = answer(r, "商品评分和销量", a["context"])
        self.assertEqual({x["by"] for x in b["panels"]}, {"item"})

    def test_quantity_precision(self):
        data = Analysis()
        for i, q in enumerate(["1.12345678901", "10"], 1):
            data.consume(dict(date=f"2024-0{i}-01", item="P", list="3", units=q, expense1="1"))
        r = self.finish(data)
        series = {(p["metric"], p["by"]): p for p in r["panels"]}
        self.assertEqual(series["units", "month"]["rows"][0][1], "1.12345678901")
        self.assertEqual(series["units", "item"]["value"], "11.12345678901")
        self.assertEqual(series["list_price", "item"]["rows"][0][-1], "11.12345678901")
        self.assertEqual(series["sales", "item"]["value"], "33.37")

    def test_residual(self):
        data = Analysis()
        data.consume(
            dict(
                item="A",
                date="2025-01-01",
                units="7",
                audience="10",
                conversion="0.2",
                frequency="2",
                basket="2",
            )
        )
        r = self.finish(data)
        a = answer(r, "数量驱动")
        b = answer(r, "各因素", a["context"])
        self.assertEqual(b["panels"][0]["value"], "-1.00")
        self.assertEqual(b["issues"]["volume_gap"], 1)
