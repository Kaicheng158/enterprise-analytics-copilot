import unittest
from backend.discovery.contrast import contrast
from backend.discovery.core import Catalog
from scripts.contrast_runner import Source


class Contrasts(unittest.TestCase):
    def setUp(self):
        self.cat = Catalog(("p", "q"), (("x", "USD"), ("y", "items"), ("z", "items")))
        self.src = Source([dict(period="p", x=1, y=3, z=4), dict(period="q", x=1, y=1, z=5)])
        self.names = {"量":["z","y"], "金额":["x"], "销量":["y"]}

    def check(self, q, **opts):
        return contrast(q, self.cat, self.names, self.src, **opts)

    def test_ambiguous_or_unknown_no_reads(self):
        for q in ("「量」", "「额」", "「销量」「金额」", "「销量", "「」"):
            self.assertEqual(self.check(q)["status"], "clarify")
        self.assertEqual(self.src.reads, [])

    def test_target_cannot_be_replaced(self):
        self.assertEqual(self.check("「金额」")["status"], "no_match")
        self.assertEqual(len(self.src.reads), 3)
        self.assertEqual(self.check("「销量」")["facts"][0]["metric"], "y")

    def test_incomplete_search_cannot_assert_negative(self):
        self.assertEqual(self.check("反向", selector="prefix")["reason"], "narrow")

    def test_authorization_change_aborts(self):
        read = self.src.read

        def changed(*args):
            result = read(*args)
            self.src.rows[0]["x"] += 1
            return result

        self.src.read = changed
        self.assertEqual(self.check("反向"), dict(status="abort", reason="authorization_changed"))

    def test_forged_source_rejected(self):
        read = self.src.read
        self.src.read = lambda *args: (read(*args)[0], "1"*64)
        self.assertEqual(self.check("反向"), dict(status="abort", reason="receipt"))
