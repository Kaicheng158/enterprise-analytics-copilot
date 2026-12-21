"""A condition in the same clause must not discard independent evidence."""

from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import outlook
from backend.local_tables.reader import Stop
from tests.test_forecast_contract import HORIZON, ORDER, data, step, xml
from tests.test_forecast_coverage import ZH, TICKET


class LocalConstraintTests(TestCase):
    def test_cancel_and_restrict(self):
        for text, reason in (("Do not "+HORIZON.lower()+". "+ORDER, "cancelled"),
                             ("不要"+ZH+"。"+TICKET, "cancelled"),
                             (HORIZON+" using only ArborML. "+ORDER, "method"),
                             (ZH+"，仅使用ArborML。"+TICKET, "method")):
            with self.subTest(text=text), patch.object(outlook, "trajectory", wraps=outlook.trajectory) as fit:
                r = step(data(),text)
                self.assertEqual(fit.call_count,0)
                self.assertEqual(r["sections"][0]["missing"],[reason])
                self.assertEqual(r["sections"][1]["report"]["panels"][0]["value"],"38.00")
                self.assertNotIn(b"STUDIO     /     OUTLOOK",xml(r))
                self.assertIn(b"38.00",xml(r))

    def test_ambiguous_source_value_is_not_a_method_slot(self):
        source = data()
        parent = step(source,HORIZON+". Use Bay for this forecast. "+ORDER)
        with patch.object(outlook, "trajectory", wraps=outlook.trajectory) as fit:
            with self.assertRaises(Stop):
                step(source,"#1 Instead use three supervised models",parent)
            self.assertEqual(fit.call_count,0)

    def test_no_scope_rewrite(self):
        for clause in ("Only East", "Exclude Bay", "不要西部"):
            with self.assertRaises(Stop):
                step(data(),clause+". "+HORIZON+". "+ORDER)
        with self.assertRaises(Stop):
            step(data(),HORIZON+" using only ArborML")
