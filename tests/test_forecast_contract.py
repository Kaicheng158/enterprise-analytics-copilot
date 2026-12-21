"""C4 contract. An unavailable requirement must not invoke the training path."""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from backend.local_tables import outlook
from backend.local_tables.brief import investigate_brief
from backend.local_tables.engine import Analysis
from backend.local_tables.reader import Stop
from backend.local_tables.slides import export
from tests.test_equivalence import variants


HORIZON = "Forecast GMV for 2023-2024"
ORDER = "Calculate average order value"
REJECT = [
    "Use Prophet for this forecast",
    "Use five supervised learning models for this forecast",
    "For this forecast use at least 5 supervised algorithms",
    "Fit it with an exponential kernel",
    "It must use a Bayesian estimator",
    "The forecast must use a random forest",
    "Use only linear regression",
    "Use 3 supervised models excluding nearest neighbors",
    "Do not include a naive baseline",
    "Do not generate that forecast",
    "此预测必须使用五种监督学习模型",
    "请对该预测使用神经网络",
    "不要做这个预测",
    "Use the Prophet method for it",
    "Use a proprietary algorithm for that projection",
    "Use three supervised models for West",
]
VALID = [
    ("Do not use Prophet for this forecast", False),
    ("Compare three supervised algorithms for it", True),
    ("Use at least 3 supervised models for this forecast", True),
    ("对此预测使用三种监督学习算法", True),
    ("Do not use supervised learning for it", False),
]


def data():
    a = Analysis()
    for month in range(36):
        a.consume(dict(date=f"{2020+month//12}-{month%12+1:02d}-01", units="2",
                       client="Buyer", order=f"N{month}", price="19", group="Bay", item="A"))
    return dict(a.finish(),currency="USD")


def step(source, text, parent=None):
    return investigate_brief(source,text,parent["context"] if parent else None,prior_report=parent)


def xml(brief):
    with ZipFile(BytesIO(export([dict(text="request",report=brief)],"test"))) as files:
        return b" ".join(files.read(k) for k in files.namelist() if k.startswith("ppt/slides/slide"))


class ConstraintTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = data()

    def preserved(self, answer):
        baskets = [s for s in answer["sections"] if s["report"] and s["report"]["topic"]=="orders"]
        self.assertEqual(len(baskets),1)
        overall = baskets[0]["report"]["panels"][0]
        self.assertEqual((overall["metric"],overall["by"],overall["value"]),("basket","population","38.00"))

    def blocked(self, text):
        with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
            answer=step(self.source,text)
            self.assertEqual(spy.call_count,0)
        self.preserved(answer)
        gaps = [s for s in answer["sections"] if s["missing"]]
        self.assertTrue(gaps)
        self.assertTrue(all(not s["report"] and not s["extra"] for s in gaps))
        self.assertFalse(any(r["report"] and r["report"]["topic"]=="outlook" for r in answer["sections"]))
        slides=xml(answer)
        self.assertNotIn(b"STUDIO     /     OUTLOOK",slides)
        self.assertIn(b"EVIDENCE GAP",slides)
        self.assertIn(b"38.00",slides)
        return answer

    def test_rejections(self):
        for i,rule in enumerate(REJECT):
            for style,text in enumerate(variants([HORIZON,rule,ORDER])):
                with self.subTest(i=i,style=style):
                    self.blocked(text)

    def test_permitted(self):
        for i,(rule,learned) in enumerate(VALID):
            for style,text in enumerate(variants([HORIZON,rule,ORDER])):
                with self.subTest(i=i,style=style):
                    result=step(self.source,text)
                    self.preserved(result)
                    self.assertEqual(len(result["sections"]),2)
                    self.assertTrue(all(not s["missing"] for s in result["sections"]))
                    forecast=result["sections"][0]["report"]
                    self.assertEqual(forecast["context"]["supervised"],learned)
                    self.assertEqual(forecast["forecast"],[2023,2024])
                    self.assertEqual(len([p for p in forecast["panels"] if p["by"]=="future"]),12)

    def test_owner(self):
        for tasks in ([HORIZON,ORDER,REJECT[0]], [REJECT[0],HORIZON,ORDER],
                      [HORIZON,ORDER,"Use Prophet for #1"],
                      [HORIZON,VALID[1][0],"Do not use supervised learning",ORDER],
                      [HORIZON,"Forecast sales for 2023-2025",REJECT[0],ORDER]):
            with self.subTest(tasks=tasks):
                self.blocked(". ".join(tasks))
        r=step(self.source,". ".join([HORIZON,"Forecast sales for 2023-2025",
                                     "Use Prophet for the second forecast",ORDER]))
        self.preserved(r)
        self.assertEqual(r["sections"][0]["report"]["forecast"],[2023,2024])
        self.assertIsNone(r["sections"][1]["report"])

    def test_repair_and_restriction(self):
        b=self.blocked(". ".join([HORIZON,REJECT[0],ORDER]))
        with self.assertRaises(Stop):
            step(self.source,"#1 compare backtests",b)
        c=step(self.source,"#1 Instead use three supervised models",b)
        self.assertEqual(c["sections"][1],b["sections"][1])
        self.assertTrue(c["sections"][0]["report"]["context"]["supervised"])
        self.assertEqual(len(step(self.source,"#1 compare backtests",c)["panels"]),6)
        with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
            d=step(self.source,"Use five supervised algorithms for this forecast",c)
            self.assertEqual(spy.call_count,0)
        self.assertIsNone(d["sections"][0]["report"])
        self.assertEqual(d["sections"][1],b["sections"][1])
        self.assertIn(b"EVIDENCE GAP",xml(d))
        self.assertNotIn(b"STUDIO     /     OUTLOOK",xml(d))

    def test_scope_must_not_disappear(self):
        for p in ("Exclude West. ", "Only North. ", "不要西部。"):
            with self.assertRaises(Stop):
                step(self.source,p+HORIZON+". "+ORDER)
        for p in ("Use Prophet only", "Use exactly five supervised models"):
            with self.assertRaises(Stop):
                step(self.source,HORIZON+". "+p)
