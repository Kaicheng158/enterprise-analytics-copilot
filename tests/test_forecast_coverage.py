"""C4 supplement. Freeze the observable contract without importing parser rules."""

from random import Random
from string import ascii_letters
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import outlook
from backend.local_tables.reader import Stop
from backend.local_tables.slides import snapshots
from tests.test_equivalence import variants
from tests.test_forecast_contract import data, HORIZON, ORDER, step, xml

ZH = "预测2023年至2024年的GMV"
TICKET = "计算平均订单金额"


def cases():
    rng = Random(483125)
    names = ["".join(rng.choices(ascii_letters, k=11)) for _ in range(12)]
    rules = [
        "The sole permitted technique is CatBoost",
        "The sole permitted technique is Holt-Winters",
        "Nothing except {} is admissible",
        "{} or nothing",
        "Its estimation procedure shall be {}",
        "This must be accomplished via {}",
        "No substitute for {} will be accepted",
        "For that projection, {} exclusively",
        "唯一获准的方案为{}",
        "除此之外不得使用别的办法，限定为{}",
        "它须由{}完成",
        "该预测不得用默认方案",
        "只准采用{}",
        "本项限定{}，不接受替代品",
    ]
    for i, rule in enumerate(rules):
        forecast, order = (ZH,TICKET) if i >= 8 else (HORIZON,ORDER)
        condition = rule.format(names[i-2])
        clauses = [[forecast,condition,order], [condition,forecast,order],
                   [forecast,order,condition]][i%3]
        yield from variants(clauses)


POSITIVE = [
    ([ZH,TICKET],False),
    (["预测2023年到2024年GMV","请计算客单价"],False),
    (["请预测2023年至2024年交易额","平均每单金额"],False),
    ([ZH,"对此预测使用三种监督学习算法",ORDER],True),
    ([HORIZON,TICKET],False),
    ([HORIZON,"Do not use supervised learning for it",ORDER],False),
    ([HORIZON,"Compare three supervised models for this forecast",TICKET],True),
    ([HORIZON,ORDER,"Compare product trends"],False),
]


class CoverageTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = data()

    def ticket(self, report):
        matches = [p for s in report["sections"] if s["report"] for p in s["report"]["panels"]
                   if p["metric"]=="basket" and p["by"]=="population"]
        self.assertEqual([p["value"] for p in matches],["38.00"])

    def test_closed(self):
        prompts = list(cases())
        self.assertEqual(len(prompts),56)
        for i, prompt in enumerate(prompts):
            with self.subTest(i=i), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as trace:
                r = step(self.source,prompt)
                self.assertEqual(trace.call_count,0)
                self.ticket(r)
                self.assertTrue(any("method" in s["missing"] for s in r["sections"]))
                slides = xml(r)
                self.assertNotIn(b"STUDIO     /     OUTLOOK",slides)
                self.assertIn(b"EVIDENCE GAP",slides)
                self.assertIn(b"38.00",slides)

    def test_positive(self):
        for i,(goals,supervised) in enumerate(POSITIVE):
            for j,q in enumerate(variants(goals)):
                with self.subTest(i=i,j=j):
                    r = step(self.source,q)
                    self.ticket(r)
                    self.assertEqual(len(r["sections"]),[2,2,2,2,2,2,2,3][i])
                    self.assertFalse(any(s["missing"] for s in r["sections"]))
                    f = r["sections"][0]["report"]
                    self.assertEqual(f["forecast"],[2023,2024])
                    self.assertEqual(f["context"]["supervised"],supervised)
                    self.assertEqual(sum(p["by"]=="future" for p in f["panels"]),12)
                    self.assertIn(b"STUDIO     /     OUTLOOK",xml(r))

    def test_late_change_and_repair(self):
        for start,policy,replace in [
            (HORIZON+". "+ORDER,"The sole permitted technique is NovaQ",
             "#1 Instead use three supervised models"),
            (ZH+"。"+TICKET+"。","唯一允许的方法是NovaQ","第1项 改为使用三种监督学习模型"),
        ]:
            with self.subTest(start=start):
                a = step(self.source,start)
                with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as trace:
                    b = step(self.source,policy,a)
                    self.assertEqual(trace.call_count,0)
                self.assertEqual(a["sections"][1],b["sections"][1])
                self.assertIsNone(b["sections"][0]["report"])
                with self.assertRaises(Stop):
                    step(self.source,"#1 compare backtests",b)
                deck = snapshots({"a":dict(report=a,previous=None),"b":dict(report=b,previous="a")})
                self.assertNotIn(b"STUDIO     /     OUTLOOK",xml(deck[0]["report"]))
                c = step(self.source,replace,b)
                self.ticket(c)
                self.assertTrue(c["sections"][0]["report"]["context"]["supervised"])
                self.assertEqual(len(step(self.source,"#1 compare backtests",c)["panels"]),6)

    def test_multiple_and_filters(self):
        peer = "Forecast sales for 2023-2025"
        for directive, expected in [
            ("Its only valid choice is Vortex",[False,False]),
            ("For the first forecast, Vortex exclusively",[False,True]),
            ("For the second forecast, Vortex exclusively",[True,False]),
        ]:
            with self.subTest(rule=directive):
                r = step(self.source,". ".join([HORIZON,peer,directive,ORDER]))
                self.ticket(r)
                self.assertEqual([bool(s["report"]) for s in r["sections"][:2]],expected)
        r = step(self.source,HORIZON+". Use NovaQ for West. "+ORDER)
        with self.assertRaises(Stop):
            step(self.source,"#1 Instead use three supervised models",r)
        for prefix in ("Only North. ","Exclude Bay. ","不要西部。"):
            with self.assertRaises(Stop):
                step(self.source,prefix+ZH+"。"+TICKET)
