"""Additional selector integrity checks, distinct from the SG matrix."""
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import outlook
from backend.local_tables.reader import Stop
from tests.test_scope_generalization import pair, sample, selected, source, step


class SelectorIntegrity(TestCase):
    def setUp(self):
        self.rows = sample(0)
        self.data = source(self.rows)
        self.query = ". ".join(pair(0))+". "

    def test_recover_exact_choice(self):
        for i, rule in enumerate(("本次预测仅使用未知地区", "Limit average order value to Pine or Orchid")):
            with self.subTest(i=i):
                partial = step(self.data,self.query+rule)
                self.assertIn("Pine",partial["sections"][i]["ask"]["choices"])
                with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                    with self.assertRaises(Stop):
                        step(self.data,f"#{i+1} Unknown",partial)
                    self.assertFalse(spy.called)
                    fixed = step(self.data,f"#{i+1} Pine",partial)
                    self.assertEqual(spy.called, i==0)
                    self.assertEqual(fixed["sections"][1-i],partial["sections"][1-i])
                    self.assertEqual(fixed["sections"][i]["report"]["rows"],len(selected(self.rows,"Pine")))

    def test_residual_cannot_disappear_on_correction(self):
        for extra in (" using only a proprietary model"," except for last quarter"," or Orchid using MethodZ"):
            with self.subTest(extra=extra), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                r = step(self.data,self.query+"Restrict this forecast to Pine"+extra)
                self.assertFalse(r["sections"][0].get("ask"))
                self.assertIsNotNone(r["sections"][1]["report"])
                with self.assertRaises(Stop):
                    step(self.data,"Instead limit this forecast to Orchid",r)
                self.assertFalse(spy.called)

    def test_forecast_selection_syntax(self):
        for rule in ("限制本次预测为Orchid地区","该预测限Orchid地区","Only include the Orchid region in this forecast"):
            with self.subTest(rule=rule):
                f,b = step(self.data,self.query+rule)["sections"]
                self.assertEqual(f["report"]["rows"],len(selected(self.rows,"Orchid")))
                self.assertEqual(b["report"]["rows"],len(self.rows))

    def test_repeated_local_ambiguity_and_duplicate_names(self):
        data = source(self.rows+[dict(self.rows[0],group="ORCHID",order="new")])
        with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
            r = step(data,self.query+"Restrict the forecast to Orchid")
            self.assertIsNone(r["sections"][0]["report"])
            self.assertIsNotNone(r["sections"][1]["report"])
            with self.assertRaises(Stop):
                step(data,"#1 Orchid",r)
            self.assertFalse(spy.called)
