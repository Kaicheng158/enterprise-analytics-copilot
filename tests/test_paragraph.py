"""C1. Build independent expectations from source rows, never from generated panels."""
import csv
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables.brief import investigate_brief
from backend.local_tables.engine import analyze
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook

CASES = json.loads(Path(__file__).with_name("paragraph_cases.json").read_text())
SEEDS = (40291, 0x1CA1027)


def fixture(seed, tie=False):
    rng = random.Random(seed)
    names = ["East", "West", "North"]
    rng.shuffle(names)
    rows = []
    for m in range(24):
        amounts = [rng.randrange(76, 124), rng.randrange(35, 73), rng.randrange(1, 32)]
        if tie:
            amounts[1] = amounts[0]
        for group, amount in zip(names, amounts, strict=True):
            rows.append([f"{2023+m//12}-{1+m%12:02d}-01", group, str(amount)])
    rng.shuffle(rows)
    return rows


def source(path, rows, label="Revenue (US dollars)"):
    contents = [["Date", "Region", label], *rows]
    if path.suffix == ".xlsx":
        workbook(path, [contents])
    else:
        with path.open("w", newline="") as stream:
            csv.writer(stream).writerows(contents)
    return path


def expected(rows, group=None, year=None, by_group=False):
    totals = {}
    for d, name, x in rows:
        if (group and group != name) or (year and not d.startswith(year)):
            continue
        key = name if by_group else d[:7]
        totals[key] = totals.get(key, 0) + int(x)
    return {k: f"{v}.00" for k, v in totals.items()}


def verify(case, q, rows, data):
    try:
        reply = investigate_brief(data, q)
    except Stop:
        if case == "negative":
            return
        raise
    assert case != "negative"
    items = reply["sections"]
    assert len(items) == (3 if case == "dependent" else 2)

    def match(item, **filters):
        assert item["report"] and not item["missing"]
        panel = item["report"]["panels"][0]
        assert panel["metric"] == "sales" and panel["by"] == ("group" if filters.get("by_group") else "month")
        oracle = expected(rows, **filters)
        assert len(panel["rows"]) == len(oracle)
        assert {x[0]: x[1] for x in panel["rows"]} == oracle

    if case == "scope":
        match(items[0], year="2024")
        match(items[1], year="2024", by_group=True)
        return
    if case != "dependent":
        match(items[0], by_group=case in ("leader", "tie", "period"))
    if case == "leader":
        totals = expected(rows, by_group=True)
        match(items[1], group=max(totals, key=lambda k: float(totals[k])))
        return
    if case in ("gap", "missing"):
        assert not items[1]["report"] and items[1]["missing"] and not items[1].get("ask")
        return
    idx = 0 if case == "dependent" else 1
    ask = items[idx]
    assert not ask["report"] and ask["ask"]["slot"] == ("year" if case == "period" else "region")
    if case == "dependent":
        assert not items[1]["report"] and items[1]["missing"] == ["dependency"]
        match(items[2])
    with_invalid = "2098" if case == "period" else "Unknown"
    for invalid in (with_invalid, "West excluding returns"):
        try:
            investigate_brief(data, invalid, reply["context"], prior_report=reply)
        except Stop:
            continue
        raise AssertionError("unexpected resolution")
    if case == "tie":
        totals = expected(rows, by_group=True)
        winners = sorted(k for k, v in totals.items() if float(v) == max(map(float, totals.values())))
        assert sorted(ask["ask"]["choices"]) == winners
    selected = "2024" if case == "period" else winners[0] if case == "tie" else "West"
    resolved = investigate_brief(data, selected, reply["context"], prior_report=reply)["sections"]
    assert resolved[-1 if idx == 0 else 0] == items[-1 if idx == 0 else 0]
    match(resolved[idx], **{"year" if case == "period" else "group": selected})
    if idx == 0:
        match(resolved[1], group=selected)


class ParagraphTests(TestCase):
    def test_source_oracle(self):
        for seed in SEEDS:
            for i, (case, question) in enumerate(CASES):
                with self.subTest(seed=seed, case=i), TemporaryDirectory() as tmp:
                    rows = fixture(seed, case == "tie")
                    path = source(Path(tmp)/"input.csv", rows, "Revenue (USD)")
                    verify(case, question, rows, analyze(path, [0], lambda *_: None))

    def test_cross_domain_prose(self):
        from tests.test_table_objectives import CASES as goals, REQUIRED
        from scripts.verify_table_brief import inputs

        with TemporaryDirectory() as tmp:
            for i, (f, indexes, original, _, required, *_) in enumerate(inputs(Path(tmp))):
                data = analyze(f, indexes or [0], lambda *_: None)
                for questions, checks in ((goals[i], REQUIRED[i]), (original, required)):
                    with self.subTest(group=i, first=questions is original):
                        report = investigate_brief(data, ". ".join(questions))
                        self.assertEqual(len(report["sections"]), len(questions))
                        for unit, keys in zip(report["sections"], checks, strict=True):
                            self.assertTrue(unit["report"])
                            panels = unit["report"]["panels"] + (
                                unit["extra"]["report"]["panels"] if unit["extra"] else [])
                            seen = {p["metric"]+"."+p["by"] for p in panels}
                            self.assertLessEqual(set(keys.split()), seen)

    def test_ambiguous_month(self):
        with TemporaryDirectory() as tmp:
            rows = fixture(9351)
            data = analyze(source(Path(tmp)/"t.csv", rows), [0], lambda *_: None)
            for q in ("Sales trend. How much revenue in March?", "看销售趋势。三月的销售额呢？"):
                parent = investigate_brief(data, q)
                self.assertEqual(parent["sections"][1]["ask"]["choices"], ["2023", "2024"])
                child = investigate_brief(data, "2023", parent["context"], prior_report=parent)
                self.assertEqual(parent["sections"][0], child["sections"][0])
                scoped = child["sections"][1]["report"]
                self.assertEqual(scoped["context"]["months"], ["2023-03"])
                self.assertEqual(scoped["panels"][0]["value"], expected(rows)["2023-03"])
                follow = investigate_brief(data, "West", child["context"], prior_report=child)
                self.assertEqual(follow["context"]["months"], ["2023-03"])
                self.assertEqual(follow["panels"][0]["value"], expected(rows, "West")["2023-03"])
