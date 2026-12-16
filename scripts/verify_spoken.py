"""Isolated synthetic PostgreSQL verification of decision follow-ups."""
from datetime import date
from unittest.mock import patch

from backend.datasets.parser import ParseFailure
from backend.datasets.analysis_models import DatasetAnalysisSettings
from backend.discovery.core import Catalog,digest
from backend.discovery.decision import Target
from backend.discovery.targets import Capacity
from backend.discovery.conversion import Effort
from backend.discovery.spoken import SpokenDialogue
from backend.discovery.source import AuthorizedSeries
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
from tests.db.test_dataset_analysis_tools import DatasetAnalysisDatabaseTests as Fixture
from scripts.demo_decision import example


def verify(h):
    project = h.create_project()
    data = example()
    data["terms"]["capacity"] = ["可调整次数上限"]
    data["terms"].update(minutes=["核准总分钟"],units=["核准调整次数"])
    csv = "period,region,done,work,capacity,minutes,units\n" + "".join(
        f"{r['period']},{r['group']},{r['done']},{r['work']},300,"
        f"{120 if r['group']=='g_a' else 180},2\n" for r in data["rows"])
    meta = h.metadata("decision.csv","Decision",[
        dict(name="period",kind="date",required=True),
        dict(name="region",kind="text",required=True),
        *(dict(name=k,kind="decimal",required=True) for k in data["terms"])])
    binding = h.binding(h.upload(project.project_id,key="spoken-check-000001",
                                 source=csv.encode(),metadata=meta))
    runtime = AuthorizedDatasetAnalysisRuntime(h.connections,h.authorization,h.persistence,
        principal=h.owner,project_id=project.project_id,settings=DatasetAnalysisSettings(enabled=True))
    source = AuthorizedSeries(runtime,binding,"period","region")
    fields = tuple(data["pair"])
    catalog = Catalog(tuple(data["periods"]),tuple((k,"number") for k in data["terms"]),(fields,),allow_mix=True)
    target = Target(source.identity(),fields,catalog.periods,"higher",80)

    def chat():
        return SpokenDialogue(catalog,data["terms"],source,lambda:date(2026,4,18),target=target,
                              capacity=Capacity(target,'capacity'),effort=Effort(target,'minutes','units'))

    one,two = chat(),chat()
    with patch.object(runtime,"aggregate",wraps=runtime.aggregate) as reads:
        for dialogue in (one,two):
            h.assertEqual(dialogue.start("上月环比接单中修复比例")["status"],"verified")
        h.assertEqual(reads.call_count,8)
        h.assertEqual(one.start("每单要0小时，共10小时")["reason"],"rate")
        h.assertEqual(reads.call_count,8)
        result = one.start("每单要2小时，共10小时，哪个组能达标")
        h.assertEqual(result["reason"],"conflict")
        h.assertEqual(len({r for line in result["lines"] for r in line["sources"]}),10)
        h.assertEqual(reads.call_count,14)
        changed = one.start("总工时改成5小时")["allocation"]["variants"]
        h.assertEqual(changed["approved"]["plans"][0]["used"],"300")
        h.assertEqual(changed["assumption"]["plans"],[])
        h.assertEqual(one.start("按核准数据算")["allocation"]["selected"],"approved")
        h.assertEqual(reads.call_count,14)
        one.start("总工时改为299分钟")
        question = "最少还要增加多少分钟才能再多一组达标"
        for _ in range(2):
            answer = one.start(question)
            branch = answer["inverse"]["branches"]["approved"]
            h.assertEqual(branch["cases"][0]["delta"],"1")
            h.assertFalse(answer["applied"])
            h.assertEqual(len({s for line in answer["lines"] for s in line["sources"]}),10)
        h.assertEqual(reads.call_count,14)
        one.start("每组最多290分钟")
        h.assertEqual(one.start(question)["inverse"]["branches"]["approved"]["cases"][0]["blockers"],
                      ["group_minutes"])
        question = "允许同时调整共享和每组上限吗"
        for _ in range(2):
            answer = one.start(question)
            case = answer["frontier"]["branches"]["approved"]["cases"][0]
            expected = "g_"+digest([source.context.normalized_sha256,"g_a"])[:12]
            h.assertEqual(case["points"],[dict(add=["1","10"],plans=[[expected]])])
            h.assertNotIn("g_a ",str(answer["lines"]))
            h.assertIsNone(case["preferred"])
            h.assertEqual(len({s for line in answer["lines"] for s in line["sources"]}),10)
        h.assertEqual(reads.call_count,14)
        question = "能不能把两个方案里最小的增量合在一起"
        h.assertEqual(one.start(question)["proposal"]["plans"],[[expected]])
        check = one.start("共享加0分钟，每组加8分钟，够吗")
        h.assertEqual(check["proposal"]["repairs"],[dict(add=["1","2"],plans=[[expected]])])
        h.assertEqual(len({s for line in check["lines"] for s in line["sources"]}),10)
        h.assertEqual(one.start("共享加1分钟，每组加10分钟，够吗")["proposal"]["plans"],[[expected]])
        h.assertEqual(reads.call_count,14)
        prior = one.start("共享加1分钟，每组加10分钟，够吗")
        question = "如果各组用时都增加10%，哪些组合仍能达标"
        stress = one.start(question)
        h.assertEqual(stress["sensitivity"]["rows"],[dict(groups=[expected],before=True,after=False,
            threshold="0",bottleneck=["pool_minutes","group_minutes"],usage=["330","330"],
            violations=["pool_minutes","group_minutes"])])
        h.assertEqual(len({s for line in stress["lines"] for s in line["sources"]}),10)
        h.assertTrue(one.start("那0%呢")["sensitivity"]["rows"][0]["after"])
        h.assertEqual(one.start("再核验原候选"),prior)
        h.assertEqual(reads.call_count,14)
        result = one.start("各组用时增加10%，同时共享工时减少10%")
        h.assertEqual(result["joint"]["leaders"],[])
        h.assertEqual(result["joint"]["tested"],["270","300"])
        h.assertEqual(result["joint"]["rows"][0]["flips"],[["demand"],["pool_minutes"]])
        question = "展开复核"
        check = one.start(question)
        h.assertEqual(check["joint"],result["joint"])
        h.assertEqual(check["work"],0)
        h.assertEqual(len({s for line in check["lines"] for s in line["sources"]}),10)
        h.assertEqual(one.start("再核验原候选"),prior)
        h.assertEqual(one.start("只说最稳的方案和原因")["joint"]["leaders"],[[expected]])
        h.assertEqual(reads.call_count,14)
        vague = "每件都慢一成，大家可用的总时间少半成"
        h.assertEqual(one.start(vague)["reason"],"spoken_unit")
        h.assertEqual(one.start("回到原案"),prior)
        h.assertEqual(one.start(vague)["reason"],"spoken_unit")
        h.assertEqual(one.start("按效率算")["joint"]["delta"],["100/9","-5","0"])
        h.assertEqual(one.start(vague)["reason"],"spoken_unit")
        h.assertEqual(one.start("取消")["status"],"cancelled")
        h.assertEqual(one.start("展开复核")["joint"]["delta"],["100/9","-5","0"])
        h.assertEqual(one.start(vague)["reason"],"spoken_unit")
        h.assertEqual(reads.call_count,14)
        question = "按耗时算"
    original = runtime.aggregate

    def revoked(req):
        result = original(req)
        h.authorization.revoke_project(h.owner,project.project_id)
        return result

    with patch.object(runtime,"aggregate",side_effect=revoked) as reads:
        for dialogue in (two,one):
            denied = dialogue.start(question if dialogue is one else "共10小时，哪些组能达标")
            h.assertEqual(denied["status"],"abort")
            h.assertEqual(set(denied),{"status","reason"})
        h.assertEqual(reads.call_count,1)
    print("PASS spoken: pending, inverse rate, cancel, switches, redisplay, exact restore, zero extra reads, conflict, correction, 10 receipts, cache, in-flight and cached revocation")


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
