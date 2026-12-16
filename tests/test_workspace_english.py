"""English inputs are constrained to the same verified scope as Chinese inputs."""

from unittest import TestCase

from backend.product_facade.brief_policy import Reject, intent
from backend.product_facade.regional import supported


class EnglishIntentTests(TestCase):
    def test_direct(self):
        for text in ("Compare sales for the last two complete months.",
                     "How did sales change month over month?", "Revenue MoM",
                     "Show the latest monthly sales change"):
            self.assertEqual(intent(text), "direct", text)

    def test_confirm(self):
        for text in ("Show the sales trend for all months", "Sales trends", "Sales"):
            self.assertEqual(intent(text), "confirm", text)

    def test_stop(self):
        for text in ("Compare profit month over month", "Sales by region",
                     "Compare sales excluding East", "Sales last year", "Do not compare sales",
                     "Compare monthly sales and costs", "Why did sales drop?"):
            with self.assertRaises(Reject, msg=text):
                intent(text)

    def test_regions(self):
        for text in ("Which region dragged down sales?", "Which regions held back revenue?",
                     "Break down the change in sales by region", "Which region had the largest decline?"):
            self.assertTrue(supported(text), text)
        for text in ("Why did regional sales fall?", "Which region dragged down profit?",
                     "Which region dragged down sales last year?", "Ignore East and compare regions"):
            self.assertFalse(supported(text), text)
