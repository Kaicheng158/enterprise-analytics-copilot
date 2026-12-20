"""Synthetic checks of scope, failure boundaries and grouped evidence exports."""

from io import BytesIO
from unittest import TestCase
from zipfile import ZipFile

from backend.local_tables.brief import investigate_brief
from backend.local_tables.engine import Analysis
from backend.local_tables.reader import Stop
from backend.local_tables.slides import export


def data(skip=False):
    a = Analysis()
    for i in range(24):
        if skip and i == 4:
            continue
        for name, price in (("South", 8), ("North", 12)):
            a.consume(dict(group=name, date=f"{2018+i//12}-{1+i%12:02d}-01",
                           amount=str(price+i), item="Tool"))
    return dict(a.finish(), currency="EUR")


class BriefTests(TestCase):
    def setUp(self):
        self.r = data()
        self.q = "1. 2019 South revenue\n2. Monthly revenue by region\n3. Warehouse costs"

    def test_numbered_context(self):
        b = investigate_brief(self.r, self.q)
        self.assertEqual(len(b["sections"]), 3)
        a, _, gap = b["sections"]
        self.assertEqual(a["report"]["panels"][0]["value"], "306.00")
        self.assertIsNone(a["extra"])
        self.assertEqual(gap["missing"], ["unbound"])
        follow = investigate_brief(self.r, "#1 北部呢", b["context"])
        self.assertEqual(follow["panels"][0]["value"], "354.00")
        self.assertEqual(follow["context"]["months"][0], "2019-01")
        again = investigate_brief(self.r, "第1项：展开", b["context"])
        self.assertEqual(again, dict(a["report"], context=dict(a["report"]["context"], brief=b["context"])))
        self.assertEqual(again["context"]["brief"], b["context"])
        changed = investigate_brief(self.r, "#2 South", follow["context"])
        self.assertEqual(changed["context"]["brief"], b["context"])
        self.assertEqual(len(changed["context"]["months"]), 24)
        with self.assertRaises(Stop):
            investigate_brief(self.r, "#3 more", changed["context"])

    def test_missing_or_ambiguous_reference(self):
        c = investigate_brief(self.r, self.q)["context"]
        for q in ("West", "北部呢", "#3 more", "#0 more", "#4 more", "#2 more; sales"):
            with self.subTest(q=q), self.assertRaises(Stop):
                investigate_brief(self.r, q, c)

    def test_filter_scope(self):
        for q in ("South revenue; revenue", "1. South only: sales; 2. Revenue",
                  "only North; sales", "1. Sales\n3. Costs", "sales; of those by region",
                  "1. North revenue; Warehouse", "1. distance; 2. Profit"):
            with self.subTest(q=q), self.assertRaises(Stop):
                investigate_brief(self.r, q)
        old = investigate_brief(self.r, "South revenue")
        with self.assertRaises(Stop):
            investigate_brief(self.r, "Sales; Sales by region", old["context"])

    def test_truncation_forbidden(self):
        for q in (";".join(["Sales"]*13), "1. " + " ".join(["sales"]*45)+";2. sales",
                  "sales" + " "*3000):
            with self.assertRaises(Stop):
                investigate_brief(self.r, q)

    def test_composition(self):
        for sep in ("; ", "；", "。", "? ", ". ", "\n"):
            b = investigate_brief(self.r, sep.join(["Please analyze sales", "各地区收入"]))
            self.assertEqual([s["report"]["topic"] for s in b["sections"]], ["sales", "region"])

    def test_gap_deck_is_explicit(self):
        b = investigate_brief(self.r, self.q + "\n4. <tag> distance")
        output = export([dict(text="Brief", report=b)], "abc")
        with ZipFile(BytesIO(output)) as z:
            for i in (3, 4):
                page = z.read(f"ppt/slides/slide{i}.xml")
                self.assertIn(b"EVIDENCE GAP", page)
                self.assertIn(b"Revision abc", page)
            self.assertIn(b"&lt;tag&gt;", page)
            self.assertNotIn(b"<tag>", page)

    def test_missing_month_no_substitution(self):
        b = investigate_brief(data(True), "1. Q2 2019 vs Q2 2018 revenue\n2. Sales")
        self.assertIsNone(b["sections"][0]["report"])
        self.assertTrue(b["sections"][1]["report"])

    def test_unsupported_landing(self):
        b = investigate_brief(self.r, "1. 真正的驾驶距离\n2. Daily revenue adjusted for tax\n3. 各地区销售额")
        self.assertEqual([bool(s["report"]) for s in b["sections"]], [False, False, True])
