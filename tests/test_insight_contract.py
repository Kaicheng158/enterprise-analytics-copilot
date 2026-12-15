from copy import deepcopy
import json
import unittest

from backend.synthesis.insight import contract, decode, number


class InsightContract(unittest.TestCase):
    def test_rejection(self):
        draft=dict(token="a",format="chart",gap="140",relation="higher",lead="gap",
                   citations=["high.rank","high.sum","high.average","low.rank","low.sum","low.average"])
        msg=dict(role="assistant",content=json.dumps(draft))
        payload=dict(model="deepseek-flash",choices=[dict(message=msg,finish_reason="stop")],
                     usage=dict(prompt_tokens=200,completion_tokens=100,total_tokens=300))
        def run(obj):
            return decode(json.dumps(obj).encode(),draft)
        self.assertEqual(run(payload)["draft"],draft)
        for patch in (dict(gap="141"),dict(gap="140 EUR"),dict(relation="lower"),dict(token="b"),
                      dict(format="report"),dict(lead="contrast"),dict(citations=draft["citations"][1:]),
                      dict(citations=list(reversed(draft["citations"]))),dict(cause="promotion")):
            obj=deepcopy(payload)
            obj["choices"][0]["message"]["content"]=json.dumps(dict(draft,**patch))
            with self.assertRaises(ValueError):
                run(obj)
        for edit in (dict(role="user"),dict(content=""),dict(content='{"gap":0,"gap":1}'),
                     dict(tool_calls=[])):
            obj=deepcopy(payload)
            obj["choices"][0]["message"].update(edit)
            with self.assertRaises(ValueError):
                run(obj)
        payload["usage"].update(prompt_tokens=6001,total_tokens=6101)
        with self.assertRaises(ValueError):
            run(payload)

    def test_exact_money(self):
        for value in ("NaN","1e9","-Infinity","0.0000000000001","1 USD"):
            with self.assertRaises(ValueError):
                number(value)
        rows=[dict(id=str(i),value=x) for i,x in enumerate(("0","0","0","-0.01","-0.01","0"))]
        expected=contract(rows,"brief","token")
        self.assertEqual((expected["gap"],expected["relation"]),("0.01","equal"))
        rows[4]["value"]="0"
        with self.assertRaises(ValueError):
            contract(rows,"brief","token")
