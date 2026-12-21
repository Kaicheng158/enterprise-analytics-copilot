"""Negative controls are not observations of model quality."""
import json
import unittest
from unittest.mock import patch

from backend.local_tables import outlook, paragraph
from backend.local_tables.brief import investigate_brief
from backend.local_tables.reader import Stop
from backend.planning.span_plan import Planner, isolated, span_mock
from tests.test_scope_contract import source, lines, HORIZON, ORDER


class SpanAdversary(unittest.TestCase):
    def setUp(self):
        self.data = source(lines(("Fern","Slope","Gate"),9))
        self.q = ". ".join([HORIZON,ORDER,"Please use Fern and no other region for both metrics"])

    def test_minimal_transport(self):
        def inspect(raw):
            msg = json.loads(raw)
            self.assertEqual(set(msg),{"instructions","objectives","request"})
            self.assertEqual(msg["objectives"],[HORIZON.casefold(),ORDER.casefold()])
            self.assertNotIn("slope",raw.decode().casefold())
            self.assertNotIn("a"*64,raw.decode())
            self.assertLess(len(raw),512)
            self.assertEqual(json.loads(isolated(raw)),json.loads(span_mock.propose(raw)))
            return span_mock.propose(raw)
        r = investigate_brief(self.data,self.q,revision="a"*64,planner=Planner(inspect))
        self.assertEqual(r["planning"]["adapter"],"scope-spans-v2")

    def test_reject(self):
        changes = [
            ("goals","metric","average_order_value"),("goals","source",1),
            ("goals","depends_on",[]),("goals","depends_on",[0,0]),
            ("scopes","target","orders"),("scopes","start",0),("scopes","end",999),
            ("scopes","polarity","except"),("scopes","complement",False),
            ("scopes","source",True),("scopes","replace",True),
            ("scopes","sql","select 1"),(None,"version","v1"),(None,"request","a"*64),
            (None,"goals",[]),(None,"scopes",[]),(None,"goals","duplicate"),
            (None,"tool","fetch"),
        ]
        for field,key,value in changes:
            def broken(raw):
                obj = json.loads(span_mock.propose(raw))
                dest = obj[field][0] if field else obj
                dest[key] = obj["goals"]*2 if value=="duplicate" else value
                return json.dumps(obj)
            with self.subTest(key=key), patch.object(paragraph,"execute") as run, \
                 self.assertRaises(Stop):
                investigate_brief(self.data,self.q,planner=Planner(broken))
            run.assert_not_called()

    def test_scope_does_not_lift_unavailable_method(self):
        with patch.object(outlook,"trajectory") as train:
            r = investigate_brief(self.data,self.q+". Use a proprietary model for this forecast")
            self.assertFalse(r["sections"][0]["report"])
            self.assertEqual(r["sections"][1]["report"]["scope"]["group"],"Fern")
            train.assert_not_called()

    def test_whole_instruction_and_negative_complement(self):
        for bad in ("两项都只看Fern，其他地区不算，除了周末","两项都只看Fern，其他地区也算",
                    "Use Fern alone for both calculations and forecast Slope separately",
                    "Do not count Fern alone for both metrics","请只看Fern，其他地区不算"):
            with self.subTest(bad=bad), patch.object(outlook,"trajectory") as spy:
                with self.assertRaises(Stop):
                    investigate_brief(self.data,"。".join([HORIZON,ORDER,bad]))
                spy.assert_not_called()
