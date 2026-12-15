import json
import unittest
from fractions import Fraction
from backend.discovery.core import Catalog,explore,digest


def envelope(step):
    return json.dumps(dict(model="deepseek-flash",choices=[dict(finish_reason="stop",
        message=dict(role="assistant",content=json.dumps(step)))],
        usage=dict(prompt_tokens=500,completion_tokens=50,total_tokens=550))).encode()


def driver(*steps):
    plans=iter(steps)
    def respond(raw):
        data=json.loads(json.loads(raw)["messages"][1]["content"])
        step=next(plans)
        return envelope(step(data) if callable(step) else step)
    return respond


class Sample:
    def __init__(self):
        self.version="valid"
        self.values=[1,2,3,2,3,4,1,18]

    def identity(self):
        return self.version

    def read(self,name,split,catalog):
        return {"":tuple(map(Fraction,self.values))},digest([name,self.values])


def probe(name):
    return dict(probe="series",metrics=[name])


def finish(data):
    return dict(finish=[data["observations"][-1]["id"]],layout="brief",next="history")


class Discovery(unittest.TestCase):
    def setUp(self):
        self.src=Sample()
        self.cat=Catalog(tuple(map(str,range(8))),(("x","items"),("y","users")),(("x","y"),),"x")

    def result(self,*steps):
        return explore("inspect",self.cat,self.src,driver(*steps))

    def test_scope_and_quarantine(self):
        for steps,status in [
            ([probe("secret")],"abort"),([dict(probe="sql",metrics=["x"])],"abort"),
            ([dict(probe="ratio",metrics=["y","x"])],"abort"),
            ([probe("x"),dict(finish=["forged"],layout="brief",next="none")],"abort"),
            ([probe("y"),finish],"quarantine"),([probe("x"),probe("x")],"quarantine"),
            ([probe("x"),lambda d:dict(finish(d),cause="promotion")],"quarantine"),
            ([probe("x"),probe("y"),dict(probe="ratio",metrics=["x","y"]),
              dict(probe="split",metrics=["x"])],"quarantine"),
            ([dict(clarify=True)],"clarify")]:
            result=self.result(*steps)
            self.assertEqual(result["status"],status,result)
            self.assertNotIn("view",result)

    def test_revoke(self):
        def revoked(data):
            self.src.version="changed"
            return finish(data)
        self.assertEqual(self.result(probe("x"),revoked)["status"],"abort")

    def test_transport(self):
        def fail(_):
            raise TimeoutError
        self.assertEqual(explore("inspect",self.cat,self.src,fail)["reason"],"outcome_unknown")
        for raw in (b"",b'{"a":1,"a":1}',envelope(probe("x")).replace(b"assistant",b"user")):
            self.assertEqual(explore("inspect",self.cat,self.src,lambda _:raw)["status"],"quarantine")

    def test_abstention(self):
        self.src.values=[3]*8
        claim=self.result(probe("x"),finish)["claims"][0]
        self.assertEqual((claim["direction"],claim["signal"]),("flat","zero_dispersion"))
        self.src.values=[3,4]
        cat=Catalog(("a","b"),self.cat.units)
        answer=explore("inspect",cat,self.src,driver(probe("x"),finish))
        self.assertEqual(answer["claims"][0]["signal"],"insufficient_history")
        for periods in (("a",),("a","b","c")):
            answer=explore("inspect",Catalog(periods,self.cat.units),self.src,driver(probe("x")))
            self.assertEqual(answer["status"],"clarify")
        self.src.values=[1,2,3,4,5,6,7,0]
        result=self.result(probe("x"),probe("y"),dict(probe="ratio",metrics=["x","y"]))
        self.assertEqual(result["reason"],"denominator")
