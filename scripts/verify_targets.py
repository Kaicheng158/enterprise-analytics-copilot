"""Isolated synthetic PostgreSQL verification of decision follow-ups."""
from datetime import date
from unittest.mock import patch

from backend.datasets.parser import ParseFailure
from backend.datasets.analysis_models import DatasetAnalysisSettings
from backend.discovery.core import Catalog
from backend.discovery.decision import Target
from backend.discovery.targets import Capacity, TargetDialogue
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
    binding = h.binding(h.upload(project.project_id,key="targets-check-000001",
                                 source=csv.encode(),metadata=meta))
    runtime = AuthorizedDatasetAnalysisRuntime(h.connections,h.authorization,h.persistence,
        principal=h.owner,project_id=project.project_id,settings=DatasetAnalysisSettings(enabled=True))
    source = AuthorizedSeries(runtime,binding,"period","region")
    fields = tuple(data["pair"])
    catalog = Catalog(tuple(data["periods"]),tuple((k,"number") for k in data["terms"]),(fields,),allow_mix=True)
    target = Target(source.identity(),fields,catalog.periods,"higher",80)

    def chat():
        return TargetDialogue(catalog,data["terms"],source,lambda:date(2026,4,18),target=target,
                              capacity=Capacity(target,'capacity'))

    one,two = chat(),chat()
    with patch.object(runtime,"aggregate",wraps=runtime.aggregate) as reads:
        for dialogue in (one,two):
            h.assertEqual(dialogue.start("上月环比接单中修复比例")["status"],"verified")
        h.assertEqual(reads.call_count,4)
        h.assertEqual(one.start("成本多少")["status"],"stop")
        h.assertEqual(reads.call_count,4)
        for dialogue in (one,two):
            reply = dialogue.start("哪个组离目标最远")
            h.assertEqual(set(reply["panels"]),{"pp","events"})
        h.assertEqual(reads.call_count,8)
        result = one.start("哪一组最容易达标")
        h.assertEqual(result["status"],"partial")
        h.assertEqual(sorted(v["short"] for v in result["capacity"].values()),[0,0,198])
        h.assertEqual(len({r for line in result["lines"] for r in line["sources"]}),6)
        h.assertIsNone(result["feasible"])
        h.assertEqual(one.start("还差几次，净收益多少")["missing"],["value"])
        h.assertEqual(one.start("谁最容易达标")["capacity"],result["capacity"])
        h.assertEqual(reads.call_count,10)
    original = runtime.aggregate

    def revoked(req):
        result = original(req)
        h.authorization.revoke_project(h.owner,project.project_id)
        return result

    with patch.object(runtime,"aggregate",side_effect=revoked) as reads:
        for dialogue in (two,one):
            denied = dialogue.start("谁最容易达标")
            h.assertEqual(denied["status"],"abort")
            h.assertEqual(set(denied),{"status","reason"})
        h.assertEqual(reads.call_count,1)
    print("PASS targets: partial answer, scoped capacity, 6 receipts, cache, in-flight and cached revocation")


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
