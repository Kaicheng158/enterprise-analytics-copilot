"""C3. Compare each presentation with a source-derived oracle and its peers."""
from hashlib import sha256
import random
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables.brief import investigate_brief
from backend.local_tables.engine import analyze
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import inputs
from tests.test_paragraph import source, fixture, expected


SECOND_SEED = int(sha256(Path(__file__).read_bytes()).hexdigest()[:8],16)


def variants(questions):
    yield "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1))
    yield "\n".join(questions)
    yield ". ".join(questions) + "."
    yield "；".join(questions) + "。"


# Domain, request and the required evidence. Never read these from product code.
SCENARIOS = [
    (0, [("Discuss sales and profit trends and their drivers", "sales.month price_effect.bridge"),
         ("Review volume factors", "residual.month"), ("Explore cost drivers", "expense_1.month")]),
    (0, [("Compare list price and selling price", "real_price.month list_price.month"),
         ("Break down costs by component", "expense_1.month"), ("Recommendations", "profit.item")]),
    (1, [("Forecast GMV for 2019-2021 using several methods", "mae_gross.method"),
         ("Provide customer insights", "active.month"), ("Present the results in a slide deck", "@deck")]),
    (1, [("Calculate average order value", "basket.population"), ("Compare product trends", "net.month"),
         ("Describe customers by order frequency", "people.frequency")]),
    (2, [("Segment customers", "people.age_segment"), ("Explore geographic data", "sales.group"),
         ("Recommend actions based on these findings", "sales.group")]),
    (2, [("Compare age and loyalty", "people.age_segment"), ("Check driving distance", "?distance"),
         ("Provide recommendations based on the results", "?dependency")]),
    (3, [("Compare origins and destinations by transport mode", "unit_inbound.route"),
         ("Compare seasonal storage costs and utilization", "util.season"),
         ("Evaluate carriers by cost, duration and satisfaction", "score.carrier")]),
    (3, [("进口运输：按起运地和目的国比较运输模式和利润率", "delay.route?realized_profit"),
         ("仓储：核对旺淡季周转率和利用率", "util.season_market")]),
    (4, [("2024 West revenue", "$West:2024"), ("2023 East revenue", "$East:2023"),
         ("Separately, check actual mileage", "?distance")]),
    (4, [("Show 2024 revenue", "$:2024"), ("Break it down by region", "%:2024"),
         ("Show the top region's monthly trend", "$leader:2024")]),
    (4, [("某个地区的销售额", "?selection"), ("该地区的月度趋势", "?dependency"),
         ("另外看总体销售额", "$:")]),
    (4, [("2023年西部销售额", "$West:2023"), ("另外查看实际里程", "?distance"),
         ("另外查看某一年销售额", "?selection")]),
]


def read(path, idx):
    return analyze(path, idx or [0], lambda *_: None)


def reports(s):
    return [r for r in (s["report"], (s.get("extra") or {}).get("report")) if r]


def oracle(unit, code, rows):
    requested, _, gap = code.partition("?")
    assert unit["missing"] == ([gap] if gap else []), "gap"
    assert bool(unit["report"]) == bool(requested), "result"
    if not requested:
        return
    panels = [p for report in reports(unit) for p in report["panels"]]
    if requested[0] not in "$%":
        assert set(requested.split()) <= {p["metric"]+"."+p["by"] for p in panels}, "grain"
        return
    group, year = requested[1:].split(":")
    if group == "leader":
        ranked = expected(rows, year=year, by_group=True)
        group = max(ranked, key=lambda k: float(ranked[k]))
    grouped = requested.startswith("%")
    panel = panels[0]
    assert panel["metric"] == "sales" and panel["by"] == ("group" if grouped else "month")
    wanted = expected(rows, group, year, grouped)
    assert len(panel["rows"]) == len(wanted)
    assert {r[0]:r[1] for r in panel["rows"]} == wanted, "value"


def evaluate(seed):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        rows = fixture(seed)
        data = [read(f, idx) for f, idx, *_ in inputs(root)]
        data.append(read(source(root/"field.csv", rows), [0]))
        for index, (domain, pairs) in enumerate(SCENARIOS):
            pairs = list(pairs)
            if seed != 734 and index in (0, 1, 3, 6, 7, 8):
                prefix = pairs[:2]
                random.Random(seed+index).shuffle(prefix)
                pairs[:2] = prefix
            reference = None
            for style, text in enumerate(variants([q for q, _ in pairs])):
                try:
                    report = investigate_brief(data[domain], text)
                    assert bool(report.get("delivery")) == (pairs[-1][1] == "@deck"), "delivery"
                    goals = [v for _,v in pairs if v != "@deck"]
                    assert len(report["sections"]) == len(goals), "count"
                    for part, code in zip(report["sections"], goals, strict=True):
                        oracle(part, code, rows)
                    observation = [(s["missing"], s.get("ask"), reports(s)) for s in report["sections"]]
                    if reference is None:
                        reference = observation
                    assert observation == reference, "parity"
                except (AssertionError, Stop, KeyError) as exc:
                    yield index, style, str(exc) or "assertion"
                else:
                    yield index, style, "ok"


DEEP = [
    "Monthly revenue. Revenue for a specific region. Then its monthly trend. Separately, revenue for a specific year.",
    "月度销售额。查看某个地区的销售额。再看该地区的月度趋势。另外查看某一年的销售额。",
]


def ask(data, text, previous=None):
    return investigate_brief(data, text, previous["context"] if previous else None, prior_report=previous)


class EquivalenceTests(TestCase):
    def test_variants(self):
        for seed in (734, SECOND_SEED):
            results = list(evaluate(seed))
            self.assertEqual(len(results),48)
            self.assertEqual([v for v in results if v[-1] != "ok"],[])

    def test_deep(self):
        with TemporaryDirectory() as tmp:
            for i, root in enumerate(DEEP):
                rows = fixture(SECOND_SEED+i)
                data = read(source(Path(tmp)/"q.csv", rows), [0])
                base = ask(data, root)
                self.assertEqual([s["missing"] for s in base["sections"]],
                                 [[],["selection"],["dependency"],["selection"]])
                by_area = ask(data, "#2 West", base)
                self.assertEqual(by_area["sections"][0],base["sections"][0])
                done = ask(data, "#4 2024", by_area)
                self.assertEqual(done["sections"][:3],by_area["sections"][:3])
                for item, target in zip(done["sections"], ["$:","$West:","$West:","$:2024"], strict=True):
                    oracle(item, target, rows)
                first = ask(data, "#3 展开", done)
                switched = ask(data, "East", first)
                year = ask(data, "2023", switched)
                again = ask(data, "#4 more details", year)
                for item, target in zip([first,switched,year,again],
                                        ["$West:","$East:","$East:2023","$:2024"], strict=True):
                    oracle(dict(report=item,missing=[]),target,rows)

    def test_unsafe(self):
        with TemporaryDirectory() as tmp:
            data = read(source(Path(tmp)/"q.csv",fixture(71)), [0])
            for start in ("Exclude West", "Only North", "不要东部", "For these questions use South"):
                for variant in variants([start, "Sales"]):
                    with self.subTest(q=variant), self.assertRaises(Stop):
                        ask(data, variant)
            for q in ("West revenue; revenue", "West revenue. Sales.", "1. West revenue\n3. Sales",
                      "1. West revenue\nSales", "2. Sales", "1. Sales;1. Costs",
                      "West revenue. Monthly sales.", "2024 revenue. Sales by region."):
                with self.subTest(q=q), self.assertRaises(Stop):
                    ask(data, q)
