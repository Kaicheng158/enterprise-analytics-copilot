"""No live sends. Exercise the real fsync path and actual cross-process exits."""
import json
import multiprocessing
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import mvp_budget as mb


def fixture():
    return dict(model="deepseek-flash",choices=[dict(finish_reason="stop",
                message=dict(role="assistant",content='{"decision":"review"}'))],
                usage=dict(prompt_tokens=8000,completion_tokens=1536,total_tokens=9536))


def reply(_):
    return json.dumps(fixture()).encode()


def review(item):
    return item=={"decision":"review"}


def interrupted(parent):
    with mb.locked(parent/"crash",lambda _:os._exit(71),"mock","trial",[parent/"lock"]) as t:
        t.call(("once",0,0,0),"Return JSON",{},review)


def contender(parent):
    try:
        with mb.locked(parent/"conflict",reply,"mock","trial",[parent/"lock"]):
            pass
    except BlockingIOError:
        os._exit(72)


class CampaignSafety(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lock = self.root/"lock"
        self.lock.touch()

    def use(self,name,transport=reply):
        return mb.locked(self.root/name,transport,"mock","trial",[self.lock])

    def launch(self,target,code):
        p = multiprocessing.get_context("spawn").Process(target=target,args=(self.root,))
        p.start()
        p.join(20)
        self.assertEqual(p.exitcode,code)

    def test_history_and_envelope_ceiling(self):
        self.assertEqual(mb.verify(mb.PUBLIC)["reserved"],245000)
        slots = [(arm,r,i,j) for arm,(count,parts) in mb.LIMITS.items() for r in range(3)
                 for i in range(count) for j in range(parts)]
        self.assertEqual(len(set(slots)),1200)
        with self.use("cap") as t:
            for slot in slots:
                t.call(slot,"Return JSON",{},review)
            with self.assertRaises(mb.Halt):
                t.call(slots[0],"Return JSON",{},review)
        self.assertEqual(mb.audit(self.root/"cap"),(1200,6245000,"passed"))

    def test_process_exclusion_and_unknown(self):
        with self.use("first"):
            self.launch(contender,72)
        self.launch(interrupted,71)
        self.assertEqual(mb.audit(self.root/"crash"),(1,250000,"unknown"))
        with self.assertRaises(FileExistsError),self.use("crash"):
            self.fail("duplicate")
        self.assertFalse((self.root/"conflict").exists())

    def test_faults_stop_whole_campaign(self):
        for i,fn in enumerate((lambda _:1/0,lambda _:b"invalid",lambda _:b"x"*16385,
                               lambda _:(_ for _ in ()).throw(TimeoutError()),reply)):
            with self.use(str(i),fn) as t:
                with self.assertRaises(mb.Halt):
                    t.call(("dynamic",0,0,0),"Return JSON",{},lambda _:False)
                with self.assertRaises(mb.Halt):
                    t.call(("once",0,0,0),"Return JSON",{},review)
            self.assertEqual(mb.audit(self.root/str(i)),(1,250000,"stopped"))

    def test_contract(self):
        for bucket,key,value in (("usage","prompt_tokens",8001),("usage","completion_tokens",1537),
                                 ("usage","total_tokens",100),("message","reasoning_content","private"),
                                 ("message","tool_calls",[]),("outer","model","other")):
            obj = fixture()
            dest = obj if bucket=="outer" else obj["usage"] if bucket=="usage" else obj["choices"][0]["message"]
            dest[key] = value
            with self.assertRaises(mb.Halt):
                mb.response(json.dumps(obj).encode())
        with self.assertRaises(mb.Halt):
            mb.encode("A"*8000,{})
        with self.assertRaises(mb.Halt),mb.synthetic_live(self.lock):
            self.fail("no independent approval")

    def test_subcaps_and_mutation(self):
        for arm,repeat,i,j in (("semantic",3,1,0),("semantic",0,112,0),("once",1,0,2),
                               ("dynamic",0,0,4),("dynamic",0,48,0)):
            with self.assertRaises(mb.Halt):
                mb.valid((arm,repeat,i,j))
        with self.use("bad") as t:
            t.call(("semantic",0,0,0),"Return JSON",{},review)
        (self.root/"bad"/"response-0001").write_bytes(b"{}")
        with self.assertRaises(mb.Halt):
            mb.audit(self.root/"bad")
