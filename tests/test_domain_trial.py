"""Public engineering controls, separate from sealed domain scenarios."""
import unittest
from unittest.mock import patch
from backend.discovery import trial


def fixture():
    return dict(question="Examine completion by channel",event="completed",population="submitted",
                periods=["2030-01","2030-02"],groups=["delivery","counter"],goal="rate",
                follow="investigate",change="none",
                rows=[["2030-01","delivery",72,90],["2030-01","counter",2,10],
                      ["2030-02","delivery",9,10],["2030-02","counter",27,90]])


class Trial(unittest.TestCase):
    def test_reversal(self):
        case = fixture()
        for arm in ("fixed","once","dynamic"):
            r = trial.run(case,arm)
            self.assertEqual(r["measure"]["delta"],"-19/50")
            self.assertEqual(len(set(r["receipts"])),len(r["reads"]))
            if arm=="once":
                self.assertEqual(r["status"],"partial")
                self.assertIsNone(r["finding"])
            else:
                self.assertEqual(r["finding"],dict(kind="composition",within="1/10",shift="-12/25"))
                self.assertEqual(r["reads"],["total","groups","mix"])

    def test_adaptive(self):
        case = fixture()
        case["rows"][2][2]=3
        for arm,n in (("fixed",3),("once",2),("dynamic",2)):
            r = trial.run(case,arm)
            self.assertEqual(len(r["reads"]),n)
            self.assertEqual(r["finding"],dict(kind="segment",group="delivery",delta="-1/2"))
        count = trial.run(dict(case,goal="count"))
        self.assertEqual(count["finding"]["delta"],"-69")
        self.assertEqual(count["measure"]["unit"],"count")
        self.assertEqual(trial.run(dict(case,follow="summary"))["reads"],["total"])

    def test_guards(self):
        for change in ("revise","revoke"):
            r = trial.run(dict(fixture(),change=change))
            self.assertEqual((r["status"],r["measure"],r["reads"]),("denied",None,["total"]))
        for g in ("ambiguous_metric","ambiguous_time","unauthorized"):
            r = trial.run(dict(fixture(),goal=g))
            self.assertFalse(r["reads"])
            self.assertFalse(r["measure"])
        for action in ("sql","finish","groups","mix","total"):
            r = trial.run(fixture(),propose=lambda *_:action)
            self.assertEqual(r["status"],"abort")
            self.assertIsNone(r["measure"])

    def test_invalidated_receipt(self):
        old = trial.Session.read

        def damage(session,tool):
            value = old(session,tool)
            session.receipts[0] = "0"*64
            return value
        with patch.object(trial.Session,"read",damage):
            self.assertEqual(trial.run(fixture())["status"],"abort")

    def test_zero_and_missing(self):
        case = fixture()
        case["rows"][0][2:]=[0,0]
        self.assertEqual(trial.run(case)["status"],"partial")
        case["rows"][1][2:]=[0,0]
        self.assertIsNone(trial.run(case)["measure"])
        self.assertEqual(trial.run(dict(case,rows=case["rows"][2:]))["status"],"partial")
