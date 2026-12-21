"""Additional adversarial cases after the frozen C4 contract."""

from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import outlook
from backend.local_tables.reader import Stop
from backend.local_tables.slides import snapshots
from tests.test_forecast_contract import HORIZON, ORDER, data, step


class BranchTests(TestCase):
    def test_qualified_restatement_and_unknown_method(self):
        source = data()
        for restriction in ("It should rely on ETS", "Based on Holt-Winters",
                            "Use Prophet for the 2023-2024 forecast", "Do not forecast GMV for 2023-2024",
                            "该预测改用另一种算法", "It has to be fitted with a cubic spline"):
            with self.subTest(restriction=restriction), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                r = step(source, ". ".join([HORIZON,restriction,ORDER]))
                self.assertEqual(spy.call_count,0)
                self.assertEqual(len(r["sections"]),2)
                self.assertIsNone(r["sections"][0]["report"])
                self.assertEqual(r["sections"][1]["report"]["topic"],"orders")
        with self.assertRaises(Stop):
            step(source, HORIZON+". Use West for all tasks. "+ORDER)

    def test_localized_correction(self):
        first = step(data(), HORIZON+". 此预测必须使用五种监督学习模型. "+ORDER)
        fixed = step(data(), "#1 改为使用三种监督学习模型", first)
        self.assertTrue(fixed["sections"][0]["report"]["context"]["supervised"])
        self.assertEqual(step(data(), "#1 对比回测", fixed)["topic"],"outlook")

    def test_standalone_branch(self):
        source = data()
        first = step(source,HORIZON)
        detail = step(source,"compare backtests",first)
        cancelled = step(source,"Use Prophet for this forecast",detail)
        self.assertIsNone(cancelled["sections"][0]["report"])
        turns = {key:dict(text="Q",previous=link,report=report) for key,link,report in (
            ("A",None,first),("B","A",detail),("C","B",cancelled),("D",None,first))}
        self.assertEqual([s["report"]["topic"] for s in snapshots(turns)],["gap","gap","brief","outlook"])
        self.assertEqual(first["topic"],"outlook")
        self.assertTrue(step(source,"Instead use three supervised models",cancelled)["sections"][0]
                        ["report"]["context"]["supervised"])
