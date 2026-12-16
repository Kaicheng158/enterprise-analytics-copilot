"""Isolated synthetic PostgreSQL verification of decision follow-ups."""
from datetime import date
from unittest.mock import patch

from backend.datasets.parser import ParseFailure
from backend.datasets.analysis_models import DatasetAnalysisSettings
from backend.discovery.core import Catalog
from backend.discovery.decision import DecisionDialogue, Target
from backend.discovery.source import AuthorizedSeries
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
from tests.db.test_dataset_analysis_tools import DatasetAnalysisDatabaseTests as Fixture
from scripts.demo_decision import example


def verify(h):
    project = h.create_project()
    data = example()
    # Reverse the timeline to force lazy splitting and a mid-probe revocation.
    csv = "period,region,done,work\n" + "".join(
        f"{data['periods'][1-data['periods'].index(row['period'])]},{row['group']},"
        f"{row['done']},{row['work']}\n" for row in data["rows"])
    meta = h.metadata("decision.csv","Decision",[
        dict(name="period",kind="date",required=True),
        dict(name="region",kind="text",required=True),
        *(dict(name=k,kind="decimal",required=True) for k in data["pair"])])
    binding = h.binding(h.upload(project.project_id,key="decision-check-000001",
                                 source=csv.encode(),metadata=meta))
    runtime = AuthorizedDatasetAnalysisRuntime(h.connections,h.authorization,h.persistence,
        principal=h.owner,project_id=project.project_id,settings=DatasetAnalysisSettings(enabled=True))
    source = AuthorizedSeries(runtime,binding,"period","region")
    fields = tuple(data["pair"])
    catalog = Catalog(tuple(data["periods"]),tuple((k,"number") for k in fields),(fields,),allow_mix=True)
    target = Target(source.identity(),fields,catalog.periods,"higher",80)

    def chat():
        return DecisionDialogue(catalog,data["terms"],source,lambda:date(2026,4,18),target=target)

    one,two = chat(),chat()
    with patch.object(runtime,"aggregate",wraps=runtime.aggregate) as reads:
        for dialogue in (one,two):
            h.assertEqual(dialogue.start("上月环比接单中修复比例")["status"],"verified")
        h.assertEqual(reads.call_count,4)
        h.assertEqual(one.start("成本多少")["status"],"stop")
        h.assertEqual(reads.call_count,4)
        answer = one.start("优先查哪个组")
        h.assertEqual(len({c["leaders"][0] for c in answer["cards"].values()}),3)
        h.assertEqual(len(set(answer["lines"][0]["sources"])),4)
        h.assertEqual(set(one.start("改善空间")["cards"]["gap"]["values"].values()),{"0","200"})
        h.assertEqual(reads.call_count,6)
    original = runtime.aggregate

    def revoked(req):
        result = original(req)
        h.authorization.revoke_project(h.owner,project.project_id)
        return result

    with patch.object(runtime,"aggregate",side_effect=revoked) as reads:
        for dialogue in (two,one):
            denied = dialogue.start("优先查哪个组")
            h.assertEqual(denied["status"],"abort")
            h.assertEqual(set(denied),{"status","reason"})
        h.assertEqual(reads.call_count,1)
    print("PASS decision: lazy probes, 3 leaders, 4 receipts, cache, in-flight and cached revocation")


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
