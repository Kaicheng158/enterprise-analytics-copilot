import unittest
from unittest.mock import patch
from backend.discovery.source import AuthorizedSeries
from backend.discovery.core import Catalog,explore
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
from backend.datasets.analysis_models import DatasetAnalysisSettings
from tests.db import test_dataset_analysis_tools as fixture
from tests.test_discovery import driver,probe,finish


class DiscoveryDB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture=fixture.DatasetAnalysisDatabaseTests
        cls.fixture.setUpClass()
        cls.addClassCleanup(cls.fixture.doClassCleanups)

    def setUp(self):
        h=self.fixture("runTest")
        h.setUp()
        self.addCleanup(h.doCleanups)
        p=h.create_project()
        binding=h.binding(h.finance_dataset(p.project_id))
        runtime=AuthorizedDatasetAnalysisRuntime(h.connections,h.authorization,h.persistence,
            principal=h.owner,project_id=p.project_id,settings=DatasetAnalysisSettings(enabled=True))
        self.source=AuthorizedSeries(runtime,binding,"period","region")
        self.cat=Catalog(("2026-01-31","2026-02-28"),(("revenue","USD"),("cost","USD")),
                         (("revenue","cost"),))

    def test_real_aggregate(self):
        def choose(data):
            self.assertNotIn("North",str(data))
            return dict(finish=[c["id"] for c in data["observations"]],layout="table",next="history")
        result=explore("inspect",self.cat,self.source,driver(probe("revenue"),
                       dict(probe="split",metrics=["revenue"]),choose))
        self.assertEqual(result["status"],"verified",result)
        self.assertEqual(result["claims"][0]["delta"],"40")
        self.assertEqual(len(result["claims"]),3)
        self.assertEqual(len(result["trace"]),3)

    def test_revision_change(self):
        original=self.source.context
        def change(data):
            self.source.context=original.model_copy(update={"authorization_version":99})
            return finish(data)
        result=explore("inspect",self.cat,self.source,driver(probe("revenue"),change))
        self.assertEqual(result["status"],"abort")
        self.assertNotIn("view",result)

    def test_bad_source(self):
        runtime=self.source.runtime
        real=runtime.aggregate
        def corrupt(req):
            return real(req).model_copy(update={"parameters_sha256":"0"*64})
        with patch.object(runtime,"aggregate",corrupt):
            result=explore("inspect",self.cat,self.source,driver(probe("cost"),finish))
        self.assertEqual(result["status"],"abort")

    def test_mix_authorized(self):
        from scripts.evaluate_mix import scripted
        from dataclasses import replace
        from fractions import Fraction
        h=self.fixture("runTest")
        h.setUp()
        self.addCleanup(h.doCleanups)
        p=h.create_project()
        data=b"period,region,events,exposure\n2026-01-01,E,10,100\n2026-01-01,W,300,1000\n2026-02-01,E,150,1000\n2026-02-01,W,35,100\n"
        meta=h.metadata("mix.csv","Mix",[
            dict(name="period",kind="date",required=True),dict(name="region",kind="text",required=True),
            dict(name="events",kind="decimal",required=True),dict(name="exposure",kind="decimal",required=True)])
        binding=h.binding(h.upload(p.project_id,key="mix-analysis-test-0001",source=data,metadata=meta))
        runtime=AuthorizedDatasetAnalysisRuntime(h.connections,h.authorization,h.persistence,
            principal=h.owner,project_id=p.project_id,settings=DatasetAnalysisSettings(enabled=True))
        source=AuthorizedSeries(runtime,binding,"period","region")
        cat=Catalog(("2026-01-01","2026-02-01"),(("events","number"),("exposure","number")),
                    (("events","exposure"),),allow_mix=True,required_mix=("events","exposure"))
        result=explore("check composition",cat,source,scripted(["events","exposure"],[]))
        self.assertEqual(result["status"],"verified",result)
        info=result["claims"][0]["decomposition"]
        self.assertTrue(info["reversal"])
        self.assertEqual(Fraction(info["within"]),Fraction(1,20))
        self.assertEqual(Fraction(info["composition"]),Fraction(-9,55))
        wrong=replace(cat,units=(("events","USD"),("exposure","number")))
        self.assertEqual(explore("check",wrong,source,scripted(["events","exposure"],[]))["reason"],"unit")
