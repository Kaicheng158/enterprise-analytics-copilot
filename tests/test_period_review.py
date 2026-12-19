"""Public development checks. Independent holdouts are not accessible here."""
import unittest
from backend.discovery.period_review import investigate
from scripts.evaluate_period_review import inputs


class ReviewTests(unittest.TestCase):
    def test_offset_explains_total_and_keeps_scope(self):
        s = list(inputs())[2]
        s.update(regions=["A","B"], values=[["6000","4000"] for _ in range(11)]+[["12000","3000"]])
        global_view = investigate(s)
        self.assertEqual(global_view["trace"], ["scan","breakdown","stop"])
        self.assertEqual(global_view["hits"][0]["parts"], ["6000","-1000"])
        self.assertEqual(investigate(s, 1)["hits"][0]["delta"], "-1000")

    def test_incomplete_or_invalid_evidence(self):
        s = next(inputs())
        for override in ({"totals":["1"]*12}, {"months":sorted(s["months"], reverse=True)},
                         {"receipts":[]}, {"task":""}, {"values":[]}, {"id":None}):
            with self.assertRaises(ValueError):
                investigate(dict(s, **override))
        for index in (False, 0, -2):
            with self.assertRaises(ValueError):
                investigate(s, index)
        with self.assertRaises(ValueError):
            investigate(s, policy="invent")

    def test_same_calendar_transition_is_counterevidence_within_twenty_percent(self):
        s = list(inputs())[4]
        for value, reason in [(14000,"repeat"), (13999,"candidate"), (5000,"candidate")]:
            s["totals"][15] = s["values"][15][0] = str(value)
            self.assertEqual(investigate(s)["status"], reason)

    def test_no_rounding_false_positive(self):
        s = list(inputs())[7]
        s["totals"][-1] = s["values"][-1][0] = "10999"
        self.assertEqual(investigate(s)["status"], "quiet")

    def test_reversal_uses_next_observation_only_when_available(self):
        s = list(inputs())[3]
        a,b = investigate(s)["hits"]
        self.assertTrue(a["reversed"])
        self.assertFalse(b["reversed"])
        self.assertNotIn("next", investigate(list(inputs())[2])["hits"][0])
