"""C3. A method requirement modifies its computation, including across a sentence."""
from unittest import TestCase

from backend.local_tables.brief import investigate_brief
from backend.local_tables.reader import Stop
from tests.test_equivalence import variants
from tests.test_learning_outlook import generated


class MethodBindingTests(TestCase):
    def setUp(self):
        self.data = generated(9)
        self.horizon = "Forecast GMV for 2018-2019"
        self.other = "Calculate average order value"
        self.modifier = "Compare three supervised learning methods"

    def test_form_and_follow_up(self):
        for join in (" and ", ", ", ". ", "\n"):
            request = self.horizon + join + self.modifier.lower()
            if join in (". ", "\n"):
                prompts = [request+join+self.other]
            else:
                prompts = variants([request, self.other])
            for prompt in prompts:
                with self.subTest(prompt=prompt):
                    root = investigate_brief(self.data,prompt)
                    self.assertEqual(len(root["sections"]),2)
                    outlook,basket = root["sections"]
                    self.assertTrue(outlook["report"]["context"]["supervised"])
                    self.assertEqual(basket["report"]["panels"][0]["metric"],"basket")
                    check = investigate_brief(self.data,"#1 compare backtests",root["context"],prior_report=root)
                    self.assertEqual({row[0] for row in check["panels"][0]["rows"]},
                                     {"linear","neighbors","stump","carry"})

    def test_no_unrequested_fallback(self):
        for bad in ("Compare five supervised models", "Compare three supervised models in West",
                    "Compare supervised algorithms for 2028", "Compare supervised methods using Prophet"):
            for join in (" and ", "\n"):
                prompt = self.horizon+join+bad+". "+self.other
                with self.subTest(prompt=prompt):
                    reply = investigate_brief(self.data,prompt)
                    self.assertIsNone(reply["sections"][0]["report"])
                    self.assertTrue(reply["sections"][0]["missing"])
                    self.assertTrue(reply["sections"][-1]["report"])
            with self.assertRaises(Stop):
                investigate_brief(self.data,self.horizon+" and "+bad)

    def test_independent_comparison_is_not_a_method(self):
        reply = investigate_brief(self.data,self.horizon+" and compare product trends")
        self.assertEqual(len(reply["sections"]),2)
        self.assertFalse(reply["sections"][0]["report"]["context"]["supervised"])
        self.assertEqual(reply["sections"][1]["report"]["topic"],"item")
