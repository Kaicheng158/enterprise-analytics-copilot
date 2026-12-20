"""Business acceptance checks use only synthetic values."""

from decimal import Decimal
from unittest import TestCase

from backend.local_tables.engine import Analysis
from backend.local_tables.plan import answer
from backend.local_tables.reader import Stop


def sample():
    data = Analysis()
    for year in range(2023, 2025):
        for m in range(1, 13):
            for group, base, step in [("East", 70, -1), ("West", 10, 5)]:
                data.consume(
                    dict(
                        date=f"{year}-{m:02d}-01",
                        group=group,
                        amount=str(base + (year - 2023) * step + m),
                    )
                )
    return dict(data.finish(), currency="USD")


class TimeTests(TestCase):
    def setUp(self):
        self.result = sample()

    def ask(self, q, parent=None):
        return answer(self.result, q, parent and parent["context"])

    def test_yoy(self):
        r = self.ask("West revenue 2024 Q2 vs 2023 Q2")
        self.assertEqual(r["panels"][0]["rows"][0][1:5], ["15.00", 6, "45.00", "60.00"])

    def test_cross_language_repair(self):
        a = self.ask("2024年第一季度西部收入")
        self.assertEqual(a["panels"][0]["value"], "51.00")
        b = self.ask("What about East?", a)
        self.assertEqual(b["panels"][0]["value"], "213.00")
        c = self.ask("同比呢", b)
        self.assertEqual(c["netChange"], "-3.00")

    def test_direction(self):
        r = self.ask("2023年上半年比2024年上半年西部销售额变化")
        self.assertEqual(r["netChange"], "-30.00")

    def test_year(self):
        r = self.ask("2024年同比哪个地区收入下降最多")
        self.assertEqual(r["leaders"], ["East"])
        self.assertEqual(r["netChange"], "48.00")

    def test_quarter(self):
        self.assertEqual(self.ask("West revenue Q3 2024 vs Q2 2024")["netChange"], "9.00")

    def test_rate(self):
        a = self.ask("西区2024年1月同比增长率")
        self.assertEqual(a["panels"][0]["rows"][0][1], "45.45")

    def test_switch_preserves_pair(self):
        q = self.ask("West February 2024 vs January 2024 sales")
        self.assertEqual(self.ask("东部呢", q)["netChange"], "1.00")
        self.assertEqual(self.ask("2024年3月比2月收入")["netChange"], "2.00")
        self.assertEqual(self.ask("Q2 vs Q1 2024 revenue")["netChange"], "18.00")

    def test_conflicts(self):
        for q in [
            "West vs East revenue in 2024",
            "2024年第四季度同比环比销售额",
            "2024年2月比2023年西区销售",
            "2024 Q2 vs 2024 Q2 sales",
            "South 2024 revenue",
            "2024年第一季度除东区外销售额",
        ]:
            with self.subTest(q=q), self.assertRaises(Stop):
                self.ask(q)

    def test_monthly_intersections(self):
        q = self.ask("Monthly revenue by region in 2024")
        panels = q["panels"]
        self.assertEqual(
            [(p["label"], len(p["rows"])) for p in panels[1:]], [("East", 12), ("West", 12)]
        )
        self.assertEqual(panels[0]["value"], "1164.00")
        self.assertEqual(panels[1]["rows"][0][:3], ["2024-01", "70.00", 1])
        self.assertEqual(self.ask("西部呢", q)["panels"][0]["rows"], panels[2]["rows"])

    def test_drill_from_group_totals(self):
        totals = self.ask("2024年各地区收入")
        for query in ("按月呢", "By month?"):
            with self.subTest(query=query):
                r = self.ask(query, totals)
                self.assertEqual([p.get("label") for p in r["panels"]], [None, "East", "West"])
                self.assertEqual(r["panels"][1]["rows"][-1][:3], ["2024-12", "81.00", 1])
        self.assertNotIn("split", totals["context"])

    def test_unbounded_grid_does_not_fall_back_to_totals(self):
        self.result["cells"] = [
            [f"{2000+i//12}-{i%12+1:02}", f"G{g}", {"sales": "1"}, 1]
            for i in range(81)
            for g in range(100)
        ]
        with self.assertRaises(Stop):
            self.ask("Monthly sales by region")

    def test_intersections_keep_gaps(self):
        self.result["cells"] = [r for r in self.result["cells"] if r[:2] != ["2023-03", "West"]]
        w = self.ask("2023年各地区按月收入趋势")["panels"][2]
        self.assertEqual(w["rows"][2][:3], ["2023-03", None, 0])
        self.assertEqual(w["rows"][3][:3], ["2023-04", "14.00", 1])

    def test_rate_word_boundary(self):
        r = self.ask("Which region had the largest percentage decrease in 2024 vs 2023?")
        self.assertEqual(r["leaders"], ["East"])
        self.assertEqual(r["panels"][0]["rows"][0][1], "-1.31")

    def test_gap(self):
        self.result["cells"] = [row for row in self.result["cells"] if row[:2] != ["2023-04", "East"]]
        with self.assertRaises(Stop):
            self.ask("East revenue 2024 Q2 vs 2023 Q2")


class FacetTests(TestCase):
    def build(self, *rows):
        a = Analysis()
        for row in rows:
            a.consume(row)
        return dict(a.finish(), currency="USD")

    def values(self, data, q, metric, dimension):
        p = next(x for x in answer(data, q)["panels"] if x["metric"] == metric and x["by"] == dimension)
        return {r[0]: r[1] for r in p["rows"]}

    def test_volume_margin_bridge(self):
        r = self.build(
            *(
                dict(date=f"{year}-{m:02d}-01", item="S", units=q, list=p, expense1=c)
                for year, q, p, c in ((2022, "2", "10", "6"), (2023, "3", "9", "7"))
                for m in range(1, 13)
            )
        )
        a = answer(r, "年度驱动分解")
        vals = {p["metric"]: Decimal(p["rows"][0][1]) for p in a["panels"]}
        self.assertEqual(vals["profit_delta"], -24)
        self.assertEqual(vals["sales_delta"], 84)
        self.assertEqual(vals["cost_effect"], -36)

    def test_partial_year_must_not_drop_a_product(self):
        r = self.build(
            *(
                dict(date=f"{year}-{m:02d}-01", item=item, units="1", list="3", expense1="1")
                for year in (2021, 2022)
                for m in range(1, 13)
                for item in ["A", "B"]
                if item == "A" or m != 2
            )
        )
        with self.assertRaises(Stop):
            answer(r, "年度驱动分解")

    def test_route(self):
        r = self.build(
            *(
                dict(inbound=str(c), origin=g, group="Y", mode=m, units="2", delay="1", duty="1")
                for c, g, m in ((4, "L", "A"), (10, "K", "B"), (6, "L", "A"))
            )
        )
        self.assertEqual(
            self.values(r, "起运国和目的地按运输方式比较关税、延误和利润影响", "unit_inbound", "route"),
            {"L × Y × A": "2.50", "K × Y × B": "5.00"},
        )
        self.assertEqual(self.values(r, "按起运国和目的地", "inbound", "lane")["L × Y"], "10.00")

    def test_service(self):
        r = self.build(
            *(
                dict(prime=str(i), carrier=k, delivery=c, duration=d, ontime=str(i), score=s)
                for i, k, c, d, s in ((0, "A", "3", "2", "4"), (1, "B", "5", "1", "5"))
            )
        )
        self.assertEqual(
            self.values(r, "Prime 配送成本、时效、距离与满意度", "delivery", "service")["Prime"], "5.00"
        )
        self.assertEqual(
            self.values(r, "承运商综合评估", "balanced", "carrier"), {"B": "75.00", "A": "25.00"}
        )
        self.assertEqual(
            self.values(r, "承运商综合评估", "budget", "carrier"), {"A": "50.00", "B": "50.00"}
        )

    def test_storage(self):
        r = self.build(dict(storage="10", units="2", util=".25", turnover="4", group="A", season="Q"))
        self.assertEqual(
            self.values(r, "旺淡季仓储成本、利用率和周转率", "util", "season"), {"Q": "0.2500"}
        )
        self.assertEqual(
            self.values(r, "分市场按季节", "unit_storage", "season_market"), {"A × Q": "5.00"}
        )

    def test_profiles(self):
        r = self.build(
            *(dict(date="2024-01-01", amount="3", client="x", segment="E", age="29") for _ in range(3))
        )
        self.assertEqual(self.values(r, "Customer profiles", "sales", "age"), {"25–34": "9.00"})
        self.assertEqual(
            self.values(r, "按年龄和会员等级", "people", "age_segment"), {"25–34 × E": "1.00"}
        )

    def test_comparative_facets(self):
        r = self.build(
            *(
                dict(storage=v, units="2", group="A", season=k)
                for k, v in [("High", "10"), ("Low", "12")]
            )
        )
        for q in ("Peak vs off-peak storage costs by market", "按市场比较旺季和淡季仓储费用"):
            with self.subTest(q=q):
                self.assertEqual(
                    self.values(r, q, "unit_storage", "season_market"),
                    {"A × High": "5.00", "A × Low": "6.00"},
                )
        with self.assertRaises(Stop):
            answer(r, "Peak storage only")

    def test_prime_pair_not_filter(self):
        r = self.build(*(dict(prime=str(i), delivery=str(i + 2)) for i in (0, 1)))
        for q in ("Prime vs non-Prime delivery costs", "非Prime与Prime配送成本"):
            with self.subTest(q=q):
                self.assertEqual(
                    self.values(r, q, "delivery", "service"), {"Prime": "3.00", "Non-Prime": "2.00"}
                )
        for q in ("non-Prime delivery costs", "只看非Prime成本", "non-Prime vs non-Prime"):
            with self.assertRaises(Stop):
                answer(r, q)

    def test_no_unbound_facets(self):
        r = self.build(dict(amount="1", group="West", date="2024-01-01"))
        for q in (
            "Prime 配送成本",
            "按年龄和会员等级",
            "承运商综合评估",
            "West customer profiles",
            "Q2 2024 profiles",
            "起运国和目的地",
        ):
            with self.subTest(q=q), self.assertRaises(Stop):
                answer(r, q)


class OutlookTests(TestCase):
    def data(self, skip=False):
        a = Analysis()
        for i in range(25):
            if skip and i == 8:
                continue
            d = f"{2020+(i+11)//12}-{(i+11)%12+1:02d}-01"
            a.consume(dict(date=d, units="1", price="100" if i != 24 else "7000"))
            a.consume(dict(date=d, units="-1", price="30"))
        return dict(a.finish(), currency="USD")

    def test_validation_and_coverage(self):
        r = self.data()
        a = answer(r, "2020-2022 GMV trend and forecast 2023-2025")
        future = [p for p in a["panels"] if p["by"] == "future"]
        self.assertEqual(len(future), 12)
        for p in future:
            self.assertEqual(len(p["rows"]), 36)
            self.assertEqual(p["rows"][0][0], "2023-01")
            self.assertEqual(p["rows"][-1][0], "2025-12")
            if p["metric"].endswith("_net"):
                self.assertEqual({r[1] for r in p["rows"]}, {"70.00"})
        b = answer(r, "compare backtests", a["context"])
        self.assertEqual(len(b["panels"]), 6)
        self.assertTrue(
            all(
                len(p["rows"]) == 4 and all(v == "0.00" and n == 6 for _, v, n, *_ in p["rows"])
                for p in b["panels"]
            )
        )

    def test_validation_is_out_of_sample(self):
        r = self.data()
        a = answer(r, "forecast 2023-2024")
        for m, g, v, n in r["cells"]:
            if m == "2022-10":
                v["gross"] = "130"
        b = answer(r, "forecast 2023-2024")

        def error(x):
            return next(p for p in x["panels"] if p["metric"] == "mae_gross")["rows"]

        self.assertTrue(all(row[1] == "0.00" for row in error(a)))
        self.assertTrue(all(row[1] == "5.00" for row in error(b)))

    def test_wrong_ranges(self):
        for q in (
            "forecast 2023-2029",
            "West forecast 2023-2025",
            "forecast 2022-2024",
            "forecast 2025-2023",
            "forecast 2017-2019",
            "forecast 2023-2024 excluding returns",
        ):
            with self.subTest(q=q), self.assertRaises(Stop):
                answer(self.data(), q)
        with self.assertRaises(Stop):
            answer(self.data(True), "forecast 2023-2025")


class OrderIdentityTests(TestCase):
    def test_owner_collision_and_anonymous(self):
        a = Analysis()
        for client, q in (("one", "1"), ("two", "4"), ("two", "2"), ("", "4")):
            a.consume(dict(client=client, date="2024-01-01", order="X", units=q, price="7"))
        r = dict(a.finish(), currency="USD")
        self.assertEqual(answer(r, "订单件数分布")["panels"][0]["value"], "2.00")
        self.assertEqual(r["issues"]["order_conflict"], 1)
        self.assertEqual(r["issues"]["unkeyed_sale"], 1)
        p = answer(r, "按订单频次")["panels"]
        self.assertEqual(next(x["value"] for x in p if x["metric"] == "people"), "2.00")
        self.assertEqual(next(x["value"] for x in p if x["metric"] == "net"), "49.00")
        self.assertEqual(answer(r, "Sales")["panels"][0]["value"], "77.00")
