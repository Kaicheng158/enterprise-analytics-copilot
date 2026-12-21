"""SP2 persistent negative controls. Accept no profile, input or connection arguments."""
from concurrent.futures import ThreadPoolExecutor
import json
from multiprocessing import get_context
import os
from subprocess import TimeoutExpired
from threading import Event
from unittest.mock import patch

from backend.local_tables.brief import investigate_brief
from backend.local_tables import paragraph
from backend.local_tables.reader import Stop
from backend.local_tables.scope_journal import ScopeJournal, offline_planner
from backend.planning.span_plan import Planner, isolated as child, span_mock
from backend.product_facade.studio_profile import StudioProfile
from scripts.local_tables import isolated
from tests.test_scope_contract import HORIZON, ORDER, source, lines


def ask(journal, revision, transport, check=lambda:None):
    return investigate_brief(source(lines(("Tower","Park","Field"),23)),
                             ". ".join([HORIZON,ORDER,"Use Tower alone for both metrics"]),
                             revision=f"{revision:064x}",recheck=check,
                             planner=Planner(transport,journal))


def crash(root,phase,revision):
    class Kill(ScopeJournal):
        def commit_result(self,*args):
            super().commit_result(*args)
            os._exit(72)
    profile = StudioProfile.load(root)
    ask(Kill(profile.connections),revision,child if phase=="ready" else lambda _:os._exit(71))


def stopped(fn,expected="planner_review"):
    with patch.object(paragraph,"execute",side_effect=AssertionError) as run:
        try:
            fn()
        except Stop as error:
            assert str(error)==expected
        else:
            raise AssertionError("Missing refusal")
        run.assert_not_called()


def run(profile):
    planner = offline_planner(profile)
    j = planner.journal
    assert planner.transport is child
    sent = []

    def send(payload):
        sent.append(1)
        msg = json.loads(payload)
        assert set(msg)=={"objectives","instructions","request"}
        assert b"Park" not in payload and b"field" not in payload and len(payload)<512
        return child(payload)

    def records():
        with profile.connections() as c:
            return c.execute("SELECT state,reserved,response FROM table_scope.insight_mock_calls").fetchall()

    def total(n):
        rows = records()
        assert len(rows)==n and sum(r[1] for r in rows)==n*j.reserve_units
        for state,_,p in rows:
            assert (state=="ready")==bool(p)
            if p:
                assert all(x not in json.dumps(p).lower() for x in ("tower","field","park","2023"))
        return sorted(r[0] for r in rows)

    with patch.dict(os.environ,{"EAC_PROVIDER":"live","EAC_ALLOW_LIVE":"true"}):
        assert offline_planner(profile).transport is child
    r = ask(j,1,send)
    assert ask(ScopeJournal(profile.connections),1,send)==r and len(sent)==1
    assert total(1)==["ready"]
    print("lock minimal replay 3/3",flush=True)

    start,release = Event(),Event()

    def wait(payload):
        start.set()
        assert release.wait(10)
        return send(payload)
    with ThreadPoolExecutor(1) as pool:
        active = pool.submit(ask,j,2,wait)
        try:
            assert start.wait(10)
            assert total(2)==["ready","unknown"]
            stopped(lambda:ask(j,2,send))
        finally:
            release.set()
        assert active.result()["planning"] and len(sent)==2
    total(2)
    print("concurrency 1/1",flush=True)

    def timeout(payload):
        try:
            return child(payload,timeout=0)
        except TimeoutExpired:
            sent.append(1)
            raise
    stopped(lambda:ask(j,3,timeout))
    stopped(lambda:ask(j,3,send))
    assert len(sent)==3 and total(3).count("unknown")==1

    def incorrect(payload):
        result = json.loads(send(payload))
        result["goals"].pop()
        return json.dumps(result)
    stopped(lambda:ask(j,4,incorrect),"clarify")
    stopped(lambda:ask(j,4,send),"clarify")
    assert len(sent)==4 and total(4).count("rejected")==1
    print("timeout unknown invalid 3/3",flush=True)

    def auth():
        if len(sent)>4:
            raise Stop("revoked")
    stopped(lambda:ask(j,5,send,auth),"revoked")
    stopped(lambda:ask(j,5,send))
    assert len(sent)==5 and total(5).count("unknown")==2
    stopped(lambda:ask(j,1,send,auth),"revoked")
    assert len(sent)==5
    print("revocation dispatch and replay 2/2",flush=True)

    for revision,phase,code in ((6,"dispatch",71),(7,"ready",72)):
        process = get_context("spawn").Process(target=crash,args=(profile.root,phase,revision))
        process.start()
        process.join(30)
        assert process.exitcode==code
        recovered = ScopeJournal(profile.connections)
        if code==71:
            stopped(lambda:ask(recovered,revision,send))
            assert total(6).count("unknown")==3
        else:
            answer = ask(recovered,revision,send)
            assert [s["report"]["scope"]["group"] for s in answer["sections"]]==["Tower"]*2
            assert total(7).count("ready")==3
        assert len(sent)==5
    print("crash and recover 2/2",flush=True)

    class Limited(ScopeJournal):
        cap = 8*ScopeJournal.reserve_units

    limited = Limited(profile.connections)
    def attempt(i):
        try:
            return ask(limited,i,send)["planning"]["adapter"]
        except Stop as e:
            return str(e)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt,(8,9)))==["planner_quota","scope-spans-v2"]
    assert len(sent)==6 and total(8).count("ready")==4
    with profile.connections() as conn,conn.transaction():
        conn.execute("UPDATE table_scope.insight_mock_calls SET checksum='invalid' WHERE state='ready'")
    stopped(lambda:ask(j,1,send))
    assert len(sent)==6
    total(8)
    print("last allowance and checksum 2/2",flush=True)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with isolated(persistent=False) as fresh:
        run(fresh)
