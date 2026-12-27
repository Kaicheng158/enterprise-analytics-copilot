"""Same public evidence and arithmetic across the Studio diagnosis and the weekly reader."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
import unittest

from backend.local_tables import operating_import as op, weekly
from backend.local_tables.operating_fixture import workbook
from backend.local_tables.preview import isolated_result
from backend.local_tables.reader import Stop
from scripts.verify_table_brief import workbook as xlsx
from tests.test_import_adversity import select, digest


class CurrentFile(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"test.xlsx"
        self.path.write_bytes(workbook())

    def sample(self, ext, sales="200", cost="120", count=14, extra=False):
        header=["日期","商品","发货数量","销售额","净变动成本","已结算退款","币种","无关"]
        rows=[[f"2026-01-{n:02d}","A",10 if n==12 else 0,sales if n==12 else 0,
               cost if n==12 else 0,100 if n==12 else 0,"AUD","Not relevant"] for n in range(5,5+count)]
        if extra:
            rows.append(rows[0])
        path=self.path.with_suffix(ext)
        if ext==".csv":
            with path.open("w",encoding="utf-8-sig",newline="") as stream:
                csv.writer(stream).writerows([header,*rows])
        else:
            xlsx(path,[[header,*rows]])
        return path

    def test_sharing_with_weekly_import(self):
        p=self.path
        choices=select(p)
        result=op.read(p,digest(p),choices)
        report=result["report"]
        self.assertEqual(report["total"],4)
        self.assertEqual(report["missing"],[])
        self.assertEqual(report["findings"],[["loss","B",21000,"2026-01-12"],
                                              ["stale","C · L1",32000,95],["overdue","I1",25000,21]])
        self.assertEqual(report["customers"][0]["days"],40)
        self.assertEqual(report["customers"][0]["state"],"late")
        self.assertEqual(report["invoices"][1]["state"],"dispute")
        self.assertEqual(result["evidence"]["stock"]["rows"][0][0],2)
        self.assertEqual(report["products"][2]["rows"],list(range(17,30,2)))
        mapping=dict(sheet=1,header=1,cols=list(range(8))+[None],currency=None,costMode="line")
        entries=weekly.read(p,mapping)[0]
        self.assertEqual(sum(r.amount(True) for r in entries if r.product=="B" and r.day.day>=12),-21000)
        changed=op.read(p,digest(p),dict(choices,cycle=41,age=96))
        self.assertEqual(changed["report"]["total"],2)
        self.assertEqual(choices,select(p))

    def test_refunds_once_and_no_hidden_columns(self):
        for ext in (".csv",".xlsx"):
            for basis,amount in (("gross","200"),("net","100")):
                path=self.sample(ext,amount)
                result=op.read(path,digest(path),dict(select(path),basis=basis))
                self.assertEqual(result["report"]["products"][1]["contribution"],-2000)
                self.assertEqual(result["report"]["findings"],[["loss","A",2000,"2026-01-12"]])
                self.assertNotIn("Not relevant",json.dumps(result))

    def test_zero_and_missing_are_not_equivalent(self):
        for cost, expected in [("",None),("0",10000)]:
            p=self.sample(".xlsx",cost=cost)
            r=op.read(p,digest(p),select(p))
            self.assertEqual(r["report"]["products"][1]["contribution"],expected)
            self.assertEqual(r["report"]["state"],"clear" if cost else "incomplete")
            if not cost:
                self.assertIn(["products","E9","missing"],r["gaps"])

    def test_incomplete_grain_does_not_create_a_leader(self):
        for n,extra in ((13,False),(14,True)):
            p=self.sample(".csv",count=n,extra=extra)
            r=op.read(p,digest(p),select(p))
            self.assertEqual(r["report"]["products"],[])
            self.assertEqual(r["report"]["state"],"incomplete")

    def test_reject_invalid_scope_and_ambiguous_mapping(self):
        p=self.sample(".csv")
        choices=select(p)
        for edit in (dict(confirmed=False),dict(confirmed=1),dict(chosen={}),dict(through="not-a-date"),
                     dict(basis="auto"),dict(age=False),dict(cycle=4),dict(currency=""),dict(extra="sku")):
            with self.assertRaises((ValueError,Stop)):
                op.read(p,digest(p),dict(choices,**edit))
        p.write_text(p.read_text(encoding="utf-8-sig").replace("销售额","GMV"))
        self.assertEqual(op.inspect(p)["options"][0]["uncertain"],["sales"])

    def test_isolated_reader_checks_exact_bytes(self):
        p=self.path
        args=dict(choices=select(p),digest=digest(p))
        def run():
            return json.loads(isolated_result("backend.local_tables.operating_import",p,args,op.MAX_OUTPUT,26))
        self.assertEqual(run()["report"]["total"],4)
        args["digest"]=sha256(b"other").hexdigest()
        self.assertEqual(run(),{"error":"changed"})
