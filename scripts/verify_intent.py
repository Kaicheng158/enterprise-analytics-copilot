"""Isolated PostgreSQL checks using actual synthetic authorization and aggregation."""
from datetime import date
from unittest.mock import patch

from backend.datasets.parser import ParseFailure
from backend.datasets.analysis_models import DatasetAnalysisSettings
from backend.discovery.answer import answer
from backend.discovery.core import Catalog
from backend.discovery.dialogue import InvestigationDialogue
from backend.discovery.source import AuthorizedSeries
from backend.tools.dataset_analysis import AuthorizedDatasetAnalysisRuntime
from tests.db.test_dataset_analysis_tools import DatasetAnalysisDatabaseTests as Fixture


def verify(h):
    project = h.create_project()
    data = (b"period,region,events,exposure,all_items\n"
            b"2025-12-01,E,10,100,200\n2025-12-01,W,300,1000,2000\n"
            b"2026-01-01,E,150,1000,2000\n2026-01-01,W,35,100,200\n")
    names = ("events","exposure","all_items")
    meta = h.metadata("intent.csv","Intent",[
        dict(name="period",kind="date",required=True),
        dict(name="region",kind="text",required=True),
        *(dict(name=k,kind="decimal",required=True) for k in names)])
    binding = h.binding(h.upload(project.project_id,key="semantic-check-000001",source=data,metadata=meta))
    runtime = AuthorizedDatasetAnalysisRuntime(h.connections,h.authorization,h.persistence,
        principal=h.owner,project_id=project.project_id,settings=DatasetAnalysisSettings(enabled=True))
    source = AuthorizedSeries(runtime,binding,"period","region")
    catalog = Catalog(("2025-12-01","2026-01-01"), tuple((n,"number") for n in names),
                      (("events","exposure"),("events","all_items")), allow_mix=True)
    terms = {"events":["交付","交到"],"exposure":["受理件"],"all_items":["全部件"]}

    def ask(q):
        return answer(q, catalog, terms, date(2026,2,17), source)

    dialogue = InvestigationDialogue(catalog, terms, source, lambda: date(2026, 2, 17))
    question = "上月环比，受理件里交到的机会变小了吗？"
    with patch.object(runtime,"aggregate",wraps=runtime.aggregate) as reads:
        h.assertEqual(ask("交付比例上月环比")["reason"],"population")
        h.assertEqual(ask("交付次数上月")["reason"],"time")
        h.assertEqual(reads.call_count,0)
        waiting = dialogue.start("上月环比交付比例")
        for wording in ("交付中受理件比例", "受理件占交付", "交付和受理件的比例"):
            refusal = dialogue.start("上月环比" + wording)
            h.assertEqual(refusal["status"], "clarify")
            h.assertNotIn("ticket", refusal)
        h.assertEqual(dialogue.reply(waiting["ticket"], "受理件")["reason"], "stale_clarification")
        h.assertEqual(reads.call_count, 0)
        report = ask(question)
        h.assertEqual(reads.call_count,4)
        h.assertTrue(report["finding"]["reversal"])
        h.assertEqual(report["finding"]["within"],"1/20")
        h.assertEqual(report["finding"]["shift"],"-9/55")
        h.assertEqual(len({r for line in report["lines"] for r in line["sources"]}),4)
        h.assertNotIn("g_",report["lines"][1]["text"])
        h.assertEqual(ask(question), report)
        pending = dialogue.start("交付比例上月环比")
        h.assertEqual(pending["reason"], "population")
        h.assertEqual(reads.call_count, 8)
        h.assertEqual(dialogue.reply(pending["ticket"], "受理件"), report)
        h.assertEqual(reads.call_count, 12)
        pending = dialogue.start("交付比例上月环比")
        h.assertEqual(reads.call_count, 12)
        h.assertEqual(dialogue.start("请帮我看看上个月交付占受理件的比例环比怎么样"), report)
        h.assertEqual(reads.call_count, 16)
        conflict = dialogue.start("上月和前一个月受理件中交付比例高吗")
        h.assertEqual(conflict["status"], "clarify")
        h.assertEqual(reads.call_count, 16)
        for left, right, verdict in (("前一个月", "上月", True), ("上月", "前一个月", False)):
            directed = dialogue.start(f"{left}受理件中交付比例比{right}高吗")
            h.assertEqual(directed["lines"][1:], report["lines"])
            h.assertEqual(directed["lines"][0]["sources"], report["measure"]["citations"])
            h.assertIs(directed["lines"][0]["comparison"]["matches"], verdict)
            h.assertEqual(directed["measure"], report["measure"])
        h.assertEqual(reads.call_count, 24)
        changed = dialogue.start("上月环比受理件中交付比例相对变化了多少%")
        h.assertEqual(changed["lines"][0]["comparison"]["difference"], "-1250/31")
        h.assertEqual(reads.call_count, 28)
        points = dialogue.start("那百分点呢")
        h.assertEqual(points["lines"][0]["comparison"]["difference"], "-125/11")
        h.assertEqual(reads.call_count, 28)
        correction = dialogue.start("分母换成全部件")
        h.assertEqual(correction["measure"]["fields"], ["events","all_items"])
        h.assertEqual(correction["measure"]["after"], "37/440")
        h.assertEqual(reads.call_count, 32)
        h.assertFalse(dialogue.start("为什么下降了")["explanation"]["causal"])
        h.assertEqual(reads.call_count, 32)
        h.assertEqual(dialogue.start("分母改为隐藏群体")["status"], "clarify")
        h.assertEqual(reads.call_count, 32)
        other = InvestigationDialogue(catalog, terms, source, lambda: date(2026, 2, 17))
        h.assertEqual(other.start("上月环比交付总量上升还是下降")["status"], "verified")
        h.assertEqual(reads.call_count, 34)
        scoped = InvestigationDialogue(catalog, terms, source, lambda: date(2026, 2, 17))
        earlier = scoped.start("前一个月受理件中交付比例比上月高吗")
        h.assertTrue(earlier["lines"][0]["comparison"]["matches"])
        h.assertEqual(scoped.start("为什么高")["explanation"]["kind"],"composition")
        h.assertEqual(scoped.start("为什么低")["explanation"]["kind"],"false_premise")
        parts = scoped.start("哪个组贡献最大")["contribution"]
        h.assertEqual(parts["total"],"125/11")
        h.assertEqual(scoped.start("反过来呢")["lines"][0]["comparison"]["difference"],"-125/11")
        h.assertEqual(scoped.start("各组贡献多少")["contribution"]["total"],"-125/11")
        h.assertEqual(reads.call_count, 38)
        pending = dialogue.start("上月环比交付比例")
    original = runtime.aggregate
    count = 0

    def revoked(req):
        nonlocal count
        result = original(req)
        count += 1
        if count == 4:
            h.authorization.revoke_project(h.owner,project.project_id)
        return result

    with patch.object(runtime,"aggregate",revoked):
        stopped = dialogue.start("前一个月受理件中交付比例比上月高吗")
        h.assertEqual(count,4)
        h.assertEqual(stopped["status"],"abort")
        h.assertNotIn("lines", stopped)
        h.assertNotIn("measure", stopped)
        denied_parts = scoped.start("各组贡献多少")
        h.assertEqual(denied_parts["status"],"abort")
        h.assertNotIn("contribution",denied_parts)
        lost = other.start("为什么")
        h.assertEqual(lost["status"], "abort")
        h.assertNotIn("lines", lost)
        h.assertEqual(count, 4)
        denied = dialogue.reply(pending["ticket"], "受理件")
        h.assertEqual(denied["status"], "abort")
        h.assertNotIn("measure", denied)
        h.assertEqual(dialogue.reply(pending["ticket"], "受理件")["reason"], "stale_clarification")
        h.assertEqual(count, 4)
    print("PASS: corrections, reuse, revocation, directed time, role direction, single-use clarification, cross-turn revocation, zero ambiguity probes, four aggregate receipts, exact reversal, repeat, real revocation")


if __name__ == "__main__":
    Fixture.setUpClass()
    case = Fixture("runTest")
    try:
        case.setUp()
        verify(case)
    except ParseFailure as error:
        if error.code == "worker_failure":
            print("worker_failure", getattr(error, "worker_stage", "unknown"),
                  getattr(error, "worker_reason", "unknown"))
        raise
    finally:
        case.doCleanups()
        Fixture.doClassCleanups()
