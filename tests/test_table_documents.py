"""Document structure is independent of task order and analytical evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.local_tables.brief import investigate_brief
from backend.local_tables.engine import analyze
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import inputs


class DocumentTests(TestCase):
    def setUp(self):
        with TemporaryDirectory() as directory:
            file, indexes, *_ = next(inputs(Path(directory)))
            self.data = analyze(file, indexes, lambda *_: None)

    def test_reordered_memo(self):
        task = """Business questions:
1) Explore cost drivers.
2) What insights can we draw from volume factors?
3) Review pricing factors.
4) Discuss changes in revenue and profit trends and their drivers.
5) Provide recommendations for management."""
        brief = investigate_brief(self.data, task)
        self.assertEqual(len(brief["sections"]), 5)
        for step, required in zip(brief["sections"], [
                "expense_1.month cost.month", "driver_frequency.month residual.month",
                "real_price.month discount_pct.month", "sales.month profit.year price_effect.bridge",
                "profit.item"], strict=True):
            self.assertFalse(step["missing"])
            panels = step["report"]["panels"] + (step["extra"]["report"]["panels"] if step["extra"] else [])
            self.assertTrue(set(required.split()) <= {p["metric"]+"."+p["by"] for p in panels})

    def test_no_scope_laundering(self):
        for head in ("North only:", "Tasks for 2022:", "Questions excluding costs:"):
            with self.subTest(title=head), self.assertRaises(Stop):
                investigate_brief(self.data, head+"\n1. Sales\n2. Profit")
        for q in ("Investigate pricing factors excluding freight", "Show 2020 cost factors",
                  "Insight into sales trends in North and management recommendations"):
            with self.subTest(q=q), self.assertRaises(Stop):
                investigate_brief(self.data, q)

    def test_no_invented_drivers(self):
        from tests.test_table_brief import data
        partial = investigate_brief(data(), "Goals:\nShow monthly sales. Explain cost factors.")
        self.assertTrue(partial["sections"][0]["report"])
        self.assertFalse(partial["sections"][1]["report"])

    def test_dimensions_and_dependencies(self):
        with TemporaryDirectory() as tmp:
            path, indexes, *_ = list(inputs(Path(tmp)))[2]
            data = analyze(path, indexes or [0], lambda *_: None)
            for task in [
                    "Segment products and share insights. Compare customer segments. "
                    "Explore geographic data. Recommend actions based on these findings.",
                    "Compare geographic segments. Segment customers. Segment products. "
                    "Provide management recommendations based on our results."]:
                brief = investigate_brief(data, task)
                sections = brief["sections"]
                self.assertEqual(len(sections), 4)
                self.assertFalse(any(s["missing"] for s in sections))
                self.assertEqual({s["report"]["topic"] for s in sections}, {"profiles","item","region","business"})
                keys = {p["metric"]+"."+p["by"] for s in sections for p in s["report"]["panels"]}
                self.assertLessEqual({"people.age_segment", "sales.item", "score.item", "sales.group"}, keys)
            partial = investigate_brief(data, "Segment customers. Check driving distance. "
                                         "Recommend actions based on the results.")
            self.assertIsNone(partial["sections"][-1]["report"])
            self.assertEqual(partial["sections"][-1]["missing"], ["dependency"])
            with self.assertRaises(Stop):
                investigate_brief(data, "Segment only the customers in East and share insights")
