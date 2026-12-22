"""A scope never changes owner when its operand cannot be resolved."""
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import requirements, paragraph
from backend.local_tables.brief import investigate_brief
from backend.local_tables.reader import Stop
from backend.planning.span_plan import RULES, MOCK
from tests.test_scope_contract import source, lines, oracle, xml, HORIZON, ORDER, ZH, TICKET


class OperatorBinding(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = lines(("松洲","中松洲","Ash Fen"),6)
        cls.data = source(cls.rows)

    def test_missing_local_source_cannot_become_forecast_constraint(self):
        for rule in ("仅客单价采用雪湖地区","计算客单价时请剔除雪湖的订单","客单价不包括雪湖地区",
                     "Leave Ice Floe orders out of the average order value"):
            for pair in ((ZH,TICKET),(ORDER,HORIZON)):
                for planner in (RULES,MOCK):
                    with self.subTest(rule=rule,pair=pair):
                        r = investigate_brief(self.data,"。".join([*pair,rule]),planner=planner)
                        items = [s["report"] for s in r["sections"]]
                        f,a = items if pair[0]==ZH else items[::-1]
                        self.assertIsNone(a)
                        self.assertEqual(f["topic"],"outlook")
                        self.assertNotIn(b"STUDIO     /     ORDERS",xml(r))

    def test_typed_operators_bind_the_whole_operand(self):
        for rule,group,exclude in (
            ("两项都只计入中松洲地区","中松洲",False),
            ("两个目标均限定为松洲地区","松洲",False),
            ("两项都只使用中松洲地区","中松洲",False),
            ("两项都排除中松洲的订单","中松洲",True),
            ("For both metrics leave Ash Fen orders out","Ash Fen",True),
            ("No records from Ash Fen in either calculation","Ash Fen",True),
            ("Neither metric may include Ash Fen","Ash Fen",True),
            ("请将中松洲从两项结果中都剔除","中松洲",True),
            ("不论哪一项都不统计松洲地区","松洲",True),
        ):
            for planner in (RULES,MOCK):
                with self.subTest(rule=rule,planner=planner):
                    r = investigate_brief(self.data,HORIZON+". "+ORDER+". "+rule,planner=planner)
                    f,a = (i["report"] for i in r["sections"])
                    _,n,v = oracle([x for x in self.rows if (x["group"]==group)!=exclude])
                    self.assertEqual(f["scope"]["group"],group)
                    self.assertEqual((a["scope"]["orders"],a["panels"][0]["value"]),(n,v))

    def test_metric_is_part_of_owner_only_when_attached(self):
        for clause,op in (("For the GMV forecast use only Ash Fen","include"),
                          ("Exclude Ash Fen from the revenue forecast","exclude"),
                          ("本次交易额预测仅使用松洲地区","include"),
                          ("GMV预测不包括松洲","exclude")):
            for planner in (RULES,MOCK):
                with self.subTest(clause=clause):
                    r = investigate_brief(self.data,ORDER+"。"+clause+"。"+HORIZON,planner=planner)
                    a,f = [i["report"] for i in r["sections"]]
                    self.assertNotIn("scope",a)
                    self.assertEqual(f["scope"]["op"],op)
                    self.assertEqual(f["scope"]["group"],"松洲" if "松洲" in clause else "Ash Fen")
        for clause in ("Both tasks use only GMV Ash Fen","Limit the margin forecast to Ash Fen"):
            with self.subTest(clause=clause),patch.object(paragraph,"execute") as execute:
                with self.assertRaises(Stop):
                    investigate_brief(self.data,ORDER+"。"+clause+"。"+HORIZON)
                execute.assert_not_called()

    def test_backward_reference_to_a_single_restriction(self):
        for rule,idx in (("排除松洲，这条限制对两项均适用",None),
                         ("剔除松洲，这一条件适用于预测",0),
                         ("Exclude Ash Fen, this constraint applies to both tasks",None),
                         ("排除松洲，该规则仅适用于客单价",1)):
            for planner in (RULES,MOCK):
                with self.subTest(rule=rule):
                    r = investigate_brief(self.data,HORIZON+". "+ORDER+". "+rule,planner=planner)
                    for j,item in enumerate(r["sections"]):
                        scope = item["report"].get("scope")
                        if idx is None or idx==j:
                            self.assertEqual(scope["op"],"exclude")
                            self.assertEqual(scope["group"],"松洲" if "松洲" in rule else "Ash Fen")
                        else:
                            self.assertIsNone(scope)

    def test_predicate_position_and_owners(self):
        for rule,idx,op in (("Exclude Ash Fen when forecasting",0,"exclude"),
                            ("Exclude Ash Fen when calculating the order average",1,"exclude"),
                            ("做预测时只用松洲地区",0,"include"),
                            ("算客单价时只统计松洲地区",1,"include"),
                            ("Forecast only for Ash Fen",0,"include")):
            for planner in (RULES,MOCK):
                with self.subTest(rule=rule):
                    r = investigate_brief(self.data,HORIZON+". "+ORDER+". "+rule,planner=planner)
                    items = [i["report"] for i in r["sections"]]
                    self.assertNotIn("scope",items[1-idx])
                    self.assertEqual(items[idx]["scope"]["op"],op)

    def test_unconsumed_owner_or_polarity(self):
        for suffix in ("Both metrics exclude Ash Fen except Tuesdays","客单价例外地区按另表调整",
                       "Leave Ash Fen and the first week out of both tasks","两项都不排除松洲",
                       "排除松洲，这条限制不适用于两项","Exclude Ash Fen, this may apply to both tasks",
                       "排除松洲，这条规则适用于两项但不含上月"):
            with self.subTest(suffix=suffix),patch.object(paragraph,"execute") as execute:
                with self.assertRaises(Stop):
                    investigate_brief(self.data,ZH+"。"+TICKET+"。"+suffix)
                execute.assert_not_called()

    def test_old_selector_history_needs_review(self):
        r = investigate_brief(self.data,ZH+"。"+TICKET+"。两项都只使用松洲地区")
        r["context"]["scope_policy"] = "group-orders-v2"
        self.assertTrue(requirements.needs_review(r["context"]))
        self.assertFalse(any(s["report"] for s in requirements.history_view(r)["sections"]))
