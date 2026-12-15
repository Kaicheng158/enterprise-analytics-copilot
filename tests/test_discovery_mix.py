import unittest
from backend.discovery.core import Catalog,explore
from scripts.evaluate_discovery import Memory
from scripts.evaluate_mix import fixture,trial,run,scripted
from tests.test_discovery import driver,probe,finish


class MixChecks(unittest.TestCase):
    def setUp(self):
        self.rows=fixture(2,2,0)
        self.cat=Catalog(("0","1"),(("events","hits"),("exposure","samples")),
                         (("events","exposure"),),allow_mix=True,required_mix=("events","exposure"))

    def test_matrix(self):
        report=run()
        self.assertEqual(report["attempts"],90)
        self.assertEqual(sum(x["reversal"] for x in report["results"]),36)

    def test_missing(self):
        for value in (0,-1):
            self.rows[0]["exposure"]=value
            self.assertEqual(trial(self.rows,2)[0]["reason"],"denominator")
        self.assertEqual(trial(self.rows[1:],2)[0]["reason"],"missing_period")
        self.assertEqual(trial(self.rows,2,enabled=False)[0]["status"],"abort")

    def test_alignment(self):
        class Mismatch(Memory):
            def read(self,name,split,catalog):
                groups,ref=super().read(name,split,catalog)
                if name=="exposure":
                    groups["other"]=groups.pop("s1")
                return groups,ref
        answer=explore("compare",self.cat,Mismatch(self.rows),scripted(["events","exposure"],[]))
        self.assertEqual(answer["reason"],"group_coverage")
        answer=explore("compare",self.cat,Memory(self.rows),driver(probe("events"),finish))
        self.assertEqual(answer["reason"],"mix_omitted")
