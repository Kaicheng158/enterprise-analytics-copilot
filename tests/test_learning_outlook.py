"""Frozen supervised evaluation. The naïve reference is never a learned candidate."""

from decimal import Decimal as D
from unittest import TestCase
from backend.local_tables.brief import investigate_brief
from backend.local_tables.reader import Stop


def generated(change=0):
    from backend.local_tables.engine import Analysis
    table = Analysis()
    for k in range(36):
        day = f"{2015+k//12}-{k%12+1:02d}-01"
        for qty in (10 + (7*k % 13) + (change if k == 32 else 0), -k%3-3):
            table.consume(dict(date=day, group="Island", item="M", client="C",
                               order=str(k), units=str(qty), price="2"))
    return dict(table.finish(), currency="EUR")


class LearningTests(TestCase):
    def test_lag_response(self):
        from backend.local_tables.lag import predict
        # The last training input is 4. Adjacent targets are 2, 3, 4, 5.
        got = predict(list(map(D, [1, 2, 3, 4, 5])), 2)
        self.assertEqual(got["linear"], [D(5), D(5)])
        self.assertEqual(got["neighbors"][0], D(4))
        self.assertEqual(got["stump"][0], D("4.5"))
        self.assertTrue(all(a == [D(7)] * 6 for a in predict([D(7)]*10, 6).values()))

    def test_document(self):
        text = """Objectives
1. Price trends and missing royalties.
2. Compare at least 3 supervised learning algorithms for a GMV forecast 2018-2019.
3. Extract insights from a customer perspective.
4. Provide insights by country.
5. Show product insights.
6. Find other insights.
7. Present results in a slide deck."""
        r = investigate_brief(generated(), text)
        self.assertEqual(len(r["sections"]), 6)
        self.assertTrue(r["delivery"])
        self.assertIsNone(r["sections"][0]["report"])
        forecasts = r["sections"][1]["report"]
        self.assertTrue(forecasts["context"]["supervised"])
        for metric in ("gross", "returns", "net"):
            future = [p for p in forecasts["panels"] if p["metric"].startswith("projection_")
                      and p["metric"].endswith("_"+metric)]
            self.assertEqual(len(future), 4)
            self.assertTrue(all(len(p["rows"]) == 24 for p in future))
        for section in r["sections"][2:]:
            self.assertTrue(section["report"])
        detail = investigate_brief(generated(), "#2 compare backtests", r["context"])
        self.assertEqual({x[0] for x in detail["panels"][0]["rows"]},
                         {"carry","linear","neighbors","stump"})

    def test_count_and_filters(self):
        for sentence in ("Compare five supervised models", "Compare at least 4 supervised algorithms",
                         "Compare 3 supervised models for South", "Use Prophet only"):
            with self.subTest(sentence=sentence), self.assertRaises(Stop):
                investigate_brief(generated(), sentence+" for GMV forecast 2018-2019")
