import json
import unittest
from dataclasses import replace
from backend.synthesis.decision_lab import Group,compile_decision,proposal_body
from backend.synthesis.response_review import ReviewError
from tests.test_response_review import envelope

# Independent expected outcomes from source totals and counts.
CASES=[
 ("sales",240,3,180,1,60,"100","reverse","inspect_mix","check_grain"),
 ("sales",240,2,100,2,140,"70","aligned","check_grain","check_grain"),
 ("late",30,1000,10,100,20,"7/100","reverse","review_rate","check_sla"),
 ("late",30,100,10,100,20,"1/5","aligned","review_backlog","check_sla")]


def wire(obj):
    return json.dumps(envelope(obj)).encode()


class Decisions(unittest.TestCase):
    def test_cases(self):
        for domain,x,n,y,m,gap,delta,sign,action,audit in CASES:
            unit="USD" if domain=="sales" else "late_shipments"
            groups=[Group("r","South",unit,y,m),Group("r","North",unit,x,n)]
            for intent in ("triage","audit"):
                pick=action if intent=="triage" else audit
                body=proposal_body(domain,intent,groups)
                self.assertLess(len(json.dumps(body).encode()),3000)
                chosen=dict(domain=domain,focus="South" if pick=="review_rate" else "North",
                    format="action_note" if intent=="triage" else "evidence_note",action=pick,
                    gap=gap,relation=sign,metric="per_row" if domain=="sales" else "late_rate",
                    normalized_gap=delta,sources=["high.total","low.total","high.count","low.count"],
                    prose="因为促销，所以盈利增长999倍")
                base=compile_decision(domain,intent,groups)
                result=compile_decision(domain,intent,groups,wire(chosen))
                self.assertEqual(base["text"],result["text"])
                self.assertNotIn("999倍",str(result))
                self.assertIn("更低" if sign=="reverse" else "更高",result["text"])
                self.assertIn("review" if intent=="triage" else "denominators",result["view"])
                if domain=="late" and sign=="reverse":
                    self.assertIn("3%",result["text"])
                    self.assertIn("10%",result["text"])
                for patch in (dict(focus="West"),dict(gap=gap+1),dict(normalized_gap="999"),
                              dict(metric="per_customer"),dict(cause="ads"),dict(sources=[]),
                              dict(sources=chosen["sources"][::-1]),dict(action="close_site"),
                              dict(relation="equal"),dict(format="video")):
                    with self.assertRaises(ReviewError):
                        compile_decision(domain,intent,groups,wire(dict(chosen,**patch)))

    def test_scope(self):
        high=Group("r","North","late_shipments",30,1000)
        low=Group("r","South","late_shipments",10,100)
        for patch in (dict(count=None),dict(count=0),dict(revision="r2"),dict(unit="USD"),
                      dict(total=110),dict(total=30)):
            with self.assertRaises(ReviewError):
                proposal_body("late","audit",[high,replace(low,**patch)])
