"""Isolated synthetic PostgreSQL verification of decision follow-ups."""
from datetime import date
from unittest.mock import patch

from backend.datasets.parser import ParseFailure
from backend.datasets.analysis_models import DatasetAnalysisSettings
from backend.discovery.core import Catalog
from backend.discovery.decision import Target
from backend.discovery.targets import Capacity
from backend.discovery.resources import ResourceDialogue
from backend.discovery.source import AuthorizedSeries
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
from tests.db.test_dataset_analysis_tools import DatasetAnalysisDatabaseTests as Fixture
from scripts.demo_decision import example


def verify(h):
    project = h.create_project()
    data = example()
    data["terms"]["capacity"] = ["可调整次数上限"]
    # Reverse the timeline to force lazy splitting and a mid-probe revocation.
    csv = "period,region,done,work,capacity\n" + "".join(
        f"{data['periods'][1-data['periods'].index(row['period'])]},{row['group']},"
        f"{row['done']},{row['work']},2\n" for row in data["rows"])
    meta = h.metadata("decision.csv","Decision",[
        dict(name="period",kind="date",required=True),
        dict(name="region",kind="text",required=True),
        *(dict(name=k,kind="decimal",required=True) for k in data["terms"])])
    binding = h.binding(h.upload(project.project_id,key="resources-check-000001",
                                 source=csv.encode(),metadata=meta))
    runtime = AuthorizedDatasetAnalysisRuntime(h.connections,h.authorization,h.persistence,
        principal=h.owner,project_id=project.project_id,settings=DatasetAnalysisSettings(enabled=True))
    source = AuthorizedSeries(runtime,binding,"period","region")
    fields = tuple(data["pair"])
    catalog = Catalog(tuple(data["periods"]),tuple((k,"number") for k in data["terms"]),(fields,),allow_mix=True)
    target = Target(source.identity(),fields,catalog.periods,"higher",80)

    def chat():
        return ResourceDialogue(catalog,data["terms"],source,lambda:date(2026,4,18),target=target,
                              capacity=Capacity(target,'capacity'))

    one,two = chat(),chat()
    with patch.object(runtime,"aggregate",wraps=runtime.aggregate) as reads:
        for dialogue in (one,two):
            h.assertEqual(dialogue.start("上月环比接单中修复比例")["status"],"verified")
        h.assertEqual(reads.call_count,4)
        h.assertEqual(one.start("成本多少")["status"],"stop")
        h.assertEqual(reads.call_count,4)
        for dialogue in (one,two):
            h.assertEqual(dialogue.start("哪个组最值得投入资源")["reason"],"objective")
        h.assertEqual(reads.call_count,8)
        h.assertEqual(one.start("总共10次，哪些组能达标")["scenario"]["plans"],[])
        h.assertEqual(reads.call_count,8)
        result = one.start("总共200次，哪些组能达标")
        h.assertEqual(result["scenario"]["plans"],[])
        h.assertEqual(set(result["scenario"]["capacity"].values()),{2})
        h.assertEqual(len({r for line in result["lines"] for r in line["sources"]}),6)
        h.assertEqual(one.start("想让尽量多的组达标")["scenario"],result["scenario"])
        h.assertEqual(reads.call_count,10)
    original = runtime.aggregate

    def revoked(req):
        result = original(req)
        h.authorization.revoke_project(h.owner,project.project_id)
        return result

    with patch.object(runtime,"aggregate",side_effect=revoked) as reads:
        for dialogue in (two,one):
            denied = dialogue.start("总共200次，哪些组能达标")
            h.assertEqual(denied["status"],"abort")
            h.assertEqual(set(denied),{"status","reason"})
        h.assertEqual(reads.call_count,1)
    print("PASS resources: skip unnecessary capacity, partial answer, scoped capacity, 6 receipts, cache, in-flight and cached revocation")


if __name__=="__main__":
    Fixture.setUpClass()
    case = Fixture("runTest")
    try:
        case.setUp()
        verify(case)
    except ParseFailure as error:
        print(error.code,getattr(error,"worker_stage","unknown"),getattr(error,"worker_reason","unknown"))
        raise
    finally:
        case.doCleanups()
        Fixture.doClassCleanups()
