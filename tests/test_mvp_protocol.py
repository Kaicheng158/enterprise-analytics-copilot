"""Offline protocol rehearsal. Transport doubles test wiring only."""
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.planning import span_mock
from scripts import mvp_budget as mb, mvp_protocol as protocol
from tests.test_scope_contract import HORIZON,ORDER,lines,source
from tests.test_domain_trial import fixture
from tests.test_mvp_budget import fixture as envelope


class Protocol(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.lock = self.root/"lock"
        self.lock.touch()

    def transport(self,body):
        req = json.loads(body)
        prompt,msg = [x["content"] for x in req["messages"]]
        self.assertEqual(req["model"],"deepseek-flash")
        self.assertNotIn("tools",req)
        self.assertEqual(req["thinking"]["type"],"disabled")
        data = json.loads(msg)
        self.assertNotIn("rows",data)
        if prompt==protocol.SCOPE:
            content = span_mock.propose(msg)
        elif prompt==protocol.PRESENT:
            content = json.dumps(dict(focus="composition",citations=data["evidence"]["receipts"],
                                      layout="table",boundary="descriptive"))
        else:
            sequence = ["total","groups","mix"]
            content = json.dumps(dict(tools=sequence if "observations" not in data else
                                      [sequence[len(data["observations"])]]))
        r = envelope()
        r["choices"][0]["message"]["content"] = content
        return json.dumps(r).encode()

    def use(self):
        return mb.locked(self.root/"b",self.transport,"mock","protocol",[self.lock])

    def test_complete(self):
        with self.use() as t:
            s = source(lines(("Sky","Pier","Delta"),7))
            r = protocol.semantic(t,0,0,s,". ".join([HORIZON,ORDER,"Use Sky alone for both tasks"]),
                                  None,lambda r:all(x["report"]["scope"]["group"]=="Sky"
                                                    for x in r["sections"]))
            self.assertTrue(r["planning"])
            for arm in ("once","dynamic"):
                _,p = protocol.investigation(t,arm,0,0,fixture(),lambda r:r["status"]=="verified")
                self.assertEqual(p["focus"],"composition")
        self.assertEqual(mb.audit(self.root/"b"),(7,280000,"passed"))

    def test_denial_and_stop(self):
        with self.use() as t:
            for goal in ("unauthorized","ambiguous_time"):
                _,p = protocol.investigation(t,"once",0,0,dict(fixture(),goal=goal),
                                             lambda r:not r["reads"])
                self.assertFalse(p)
            self.assertFalse(t.seen)
            with self.assertRaises(mb.Halt):
                protocol.investigation(t,"once",0,1,fixture(),lambda _:False)
            with self.assertRaises(mb.Halt):
                protocol.investigation(t,"dynamic",0,2,fixture(),lambda _:True)
            self.assertEqual(len(t.seen),1)
        self.assertEqual(mb.audit(self.root/"b"),(1,250000,"stopped"))

    def test_break_after_transport_before_independent_check(self):
        with self.use() as t:
            with self.assertRaises(KeyboardInterrupt):
                protocol.investigation(t,"once",0,0,fixture(),
                                       lambda _: (_ for _ in ()).throw(KeyboardInterrupt()))
            self.assertFalse(t.open)
        self.assertEqual(mb.audit(self.root/"b"),(1,250000,"unknown"))
