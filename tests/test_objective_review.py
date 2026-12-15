import unittest
from backend.synthesis.objective_review import flags,objective_plan
from scripts.decision_trials import groups,schedule


class PolicyReview(unittest.TestCase):
    def test_matrix(self):
        for item in schedule()[:24]:
            slot=item["slot"]
            d,_,t,_=slot
            data=groups(slot)
            goal="verify" if t=="audit" else "reduce_rate" if d=="late" else "inspect_ranking"
            p=objective_plan(d,t,data,goal)
            self.assertEqual({k:p[k] for k in item["expected"]},item["expected"])
            with self.assertRaises(ValueError):
                objective_plan(d,t,data,"unsupported")

    def test_change_goal(self):
        data=groups(("late",0,"triage",1))
        self.assertEqual(objective_plan("late","triage",data,"reduce_count")["focus"],"North")
        self.assertEqual(objective_plan("late","triage",data,"reduce_rate")["focus"],"South")
        data=groups(("sales",4,"triage",1))
        self.assertEqual(objective_plan("sales","triage",data,"inspect_ranking")["action"],"inspect_mix")
        self.assertEqual(objective_plan("sales","triage",data,"verify")["action"],"check_grain")

    def test_signals(self):
        for text,truth in (("排序一致，未出现反转","aligned"),("行均值相同，没有反转","equal"),
                           ("排名出现反转","reverse")):
            self.assertEqual(flags(text,truth),[])
            for other in {"aligned","equal","reverse"}-{truth}:
                self.assertIn("relation_conflict",flags(text,other))
        self.assertIn("relation_unclear",flags("没有反转","equal"))
        self.assertIn("unsupported_certainty",flags("肯定是天气","reverse"))
