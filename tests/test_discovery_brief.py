import unittest
from fractions import Fraction

from backend.discovery.brief import explore_brief
from backend.discovery.core import Catalog, Stop
from tests.test_discovery import Sample, driver, probe


class Measures(Sample):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def read(self, name, split, catalog):
        self.calls += 1
        pair = (1, 3) if name == "x" else (4, 2)
        return {"": tuple(map(Fraction, pair))}, name * 64


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.source = Measures()
        self.catalog = Catalog(("p1", "p2"), (("x", "USD"), ("y", "items")), required="x")

    def run_pair(self, reverse=False):
        def choose(packet):
            ids = [o["id"] for o in packet["observations"]]
            return dict(finish=ids[::-1] if reverse else ids, layout="brief", next="history")
        return explore_brief("inspect", self.catalog, self.source,
                             driver(probe("x"), probe("y"), choose))

    def test_direction_without_unit_subtraction(self):
        report = self.run_pair()
        self.assertIn("相反", report["interpretation"]["text"])
        self.assertEqual([f["id"] for f in report["facts"]], report["interpretation"]["ids"])
        self.assertIn("减少 2 items", report["facts"][1]["text"])

    def test_lead_is_mandatory(self):
        with self.assertRaisesRegex(Stop, "objective_not_lead"):
            self.run_pair(True)

    def test_new_receipt_or_amount_rejected(self):
        original = self.source.read
        for field in ("receipt", "amount"):
            self.source.calls = 0

            def mutate(*args):
                matrix, receipt = original(*args)
                if self.source.calls == 4:
                    if field == "receipt":
                        receipt = "z"*64
                    else:
                        matrix[""] = (Fraction(4), Fraction(9))
                return matrix, receipt

            self.source.read = mutate
            with self.assertRaisesRegex(Stop, "evidence_changed"):
                self.run_pair()

    def test_revocation_on_last_read(self):
        original = self.source.read

        def revoke(*args):
            response = original(*args)
            if self.source.calls == 4:
                self.source.version = "revoked"
            return response

        self.source.read = revoke
        with self.assertRaisesRegex(Stop, "authorization_changed"):
            self.run_pair()

    def test_no_explanation_on_insufficient_evidence(self):
        result = explore_brief("inspect", self.catalog, self.source, driver({"clarify": True}))
        self.assertEqual(result["status"], "clarify")
        self.assertNotIn("facts", result)
