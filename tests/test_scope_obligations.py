"""Equivalent evidence citations must not turn into arbitrary plan rewrites."""
import json
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables.brief import investigate_brief
from backend.local_tables.reader import Stop
from backend.local_tables import paragraph
from backend.planning.span_plan import Planner, RULES, MOCK, span_mock
from tests.test_scope_contract import lines, source, HORIZON, ORDER, oracle


class Obligations(TestCase):
    def setUp(self):
        self.rows = lines(("Port","Port Hill","Slope"),19)
        self.data = source(self.rows)
        self.pair = HORIZON+". "+ORDER+". "

    def test_noncanonical_witness(self):
        def alternate(raw):
            body = json.loads(raw)
            p = json.loads(span_mock.propose(raw))
            p["scopes"].reverse()
            p["goals"].reverse()
            for s in p["scopes"]:
                s["end"] = body["instructions"][s["source"]].index(" alone")
            return json.dumps(p)
        prompt = self.pair+"For the forecast use Port Hill region alone. For the order average use Slope region alone"
        a = investigate_brief(self.data,prompt,planner=MOCK)
        b = investigate_brief(self.data,prompt,planner=Planner(alternate))
        self.assertNotEqual(a["planning"]["digest"],b["planning"]["digest"])
        self.assertEqual(a["sections"],b["sections"])
        self.assertEqual([s["report"]["scope"]["group"] for s in b["sections"]],["Port Hill","Slope"])

    def test_changing_membership_or_shortening_to_another_label_is_not_equivalence(self):
        q = self.pair+"For the forecast use Port Hill region alone. For the order average use Slope region alone"
        for key,val in (("end",len("for the forecast use port")),("source",1),
                        ("target","orders"),("replace",True),("start",-1)):
            def transport(raw):
                p = json.loads(span_mock.propose(raw))
                p["scopes"][0][key] = val
                return json.dumps(p)
            with self.subTest(key=key),patch.object(paragraph,"execute") as execute:
                with self.assertRaises(Stop):
                    investigate_brief(self.data,q,planner=Planner(transport))
                execute.assert_not_called()

    def test_token_roles_and_coverage(self):
        for rule in ("Across both outputs, use solely Port Hill records",
                     "两个指标均仅采用 Port Hill 区域的数据",
                     "For both measures use just the Port Hill region"):
            for planner in (RULES,MOCK):
                with self.subTest(rule=rule):
                    r = investigate_brief(self.data,self.pair+rule,planner=planner)
                    f,o = [s["report"] for s in r["sections"]]
                    self.assertEqual(f["scope"]["group"],"Port Hill")
                    _,n,v = oracle([x for x in self.rows if x["group"]=="Port Hill"])
                    self.assertEqual((o["scope"]["orders"],o["panels"][0]["value"]),(n,v))

    def test_uncovered_qualifiers(self):
        for rule in ("Both measures use just Port except weekends","两项只看Port但不含周末",
                     "Both tasks use only Port in 2021","Both tasks use only Port and Slope"):
            with self.subTest(rule=rule), patch.object(paragraph,"execute") as execute:
                with self.assertRaises(Stop):
                    investigate_brief(self.data,self.pair+rule)
                execute.assert_not_called()
