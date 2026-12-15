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
