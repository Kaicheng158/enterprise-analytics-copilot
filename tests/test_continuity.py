"""Scope must survive gaps, local repairs and typography changes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.test_equivalence import ask, oracle, read, source, fixture, variants, SECOND_SEED
from backend.local_tables.reader import Stop


class ContinuityTests(TestCase):
    def setUp(self):
        self.rows = fixture(SECOND_SEED+515)
        with TemporaryDirectory() as tmp:
            self.data = read(source(Path(tmp)/"field.csv", self.rows), [0])

    def test_sequential_slots(self):
        for prompt in ("Revenue for a specific region in a specific year. Then its monthly trend. Separately, total sales.",
                       "某一年某个地区的销售额，然后看该地区的月度趋势。另外看总体销售额。"):
            with self.subTest(prompt=prompt):
                root = ask(self.data,prompt)
                first = root["sections"][0]
                self.assertEqual(first["ask"]["slot"],"year")
                year = ask(self.data,"2023年",root)
                self.assertEqual(year["sections"][0]["ask"]["slot"],"region")
                self.assertEqual(year["sections"][1]["missing"],["dependency"])
                with self.assertRaises(Stop):
                    ask(self.data,"2024",year)
                chosen = ask(self.data,"North",year)
                for panel in chosen["sections"][:2]:
                    oracle(panel,"$North:2023",self.rows)
                self.assertEqual(chosen["sections"][2],root["sections"][2])

    def test_inherited_scope(self):
        for prompt in variants(["2024 sales","Show sales for a specific region"]):
            with self.subTest(prompt=prompt):
                choice = ask(self.data,prompt)
                end = ask(self.data,"West",choice)
                oracle(end["sections"][1],"$West:2024",self.rows)
        for prompt in variants(["West revenue","Revenue in a specific year"]):
            choice = ask(self.data,prompt)
            end = ask(self.data,"2023",choice)
            oracle(end["sections"][1],"$West:2023",self.rows)

    def test_connectors(self):
        for connector in ("，然后","然后","，同时"):
            prompt = "2023年销售额"+connector+"按地区拆分，再看排名第一的地区的每月趋势。"
            with self.subTest(connector=connector):
                report = ask(self.data,prompt)
                for unit,key in zip(report["sections"],("$:2023","%:2023","$leader:2023"),strict=True):
                    oracle(unit,key,self.rows)

    def test_no_reset_through_gaps(self):
        for first in ("West sales","Sales for a specific region","March sales"):
            for prompt in variants([first, "Check actual distance", "Revenue"]):
                with self.subTest(prompt=prompt), self.assertRaises(Stop):
                    ask(self.data,prompt)
        response=ask(self.data,"West sales. Check distance. Separately, total sales.")
        oracle(response["sections"][2],"$:",self.rows)

    def test_gap_in_comparison_does_not_lose_independent_metric(self):
        for prompt in variants(["Q1 2003 vs Q1 2002 revenue","Sales"]):
            answer = ask(self.data,prompt)
            self.assertIsNone(answer["sections"][0]["report"])
            oracle(answer["sections"][1],"$:",self.rows)
        for prompt in variants(["Unknown Q1 2003 vs Q1 2002 revenue","Sales"]):
            with self.assertRaises(Stop):
                ask(self.data,prompt)

    def test_scope_after_unknown(self):
        for prompt in variants(["Unknown territory revenue","Sales"]):
            with self.subTest(prompt=prompt), self.assertRaises(Stop):
                ask(self.data,prompt)
