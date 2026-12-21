"""S1. Independent line, order, training and presentation oracles."""
from collections import defaultdict
from decimal import Decimal as D, ROUND_HALF_UP
from unittest import TestCase
from unittest.mock import patch

from backend.local_tables import outlook
from backend.local_tables.engine import Analysis
from backend.local_tables.reader import Stop
from tests.test_forecast_contract import HORIZON, ORDER, step, xml
from tests.test_forecast_coverage import ZH, TICKET

GLOBAL = [
    "Exclude {} from all calculations",
    "For every calculation, exclude {}",
    "All results must exclude {}",
    "Do not include {} in either calculation",
    "Exclude {} throughout the analysis",
    "Use all regions except {} for both tasks",
    "所有计算都排除{}",
    "两项分析均不包括{}",
    "请从全部结果中剔除{}",
    "所有指标都不要计入{}",
    "全局排除{}",
    "两项都只统计{}",
]
LOCAL = ["Exclude {} from the forecast only","For the forecast only, omit {}",
         "仅预测排除{}","只在预测中剔除{}"]
AMBIGUOUS = ["Exclude {}", "不要{}", "Exclude {} from all calculations except one",
             "All results exclude Unknown", "所有计算排除{}和未知地区", "Only {}"]
GROUPS = [("Dune","Cedar","River"),("银湾","南岭","北港")]


def lines(names, shape):
    rows = []
    for m in range(36):
        for j, group in enumerate(names):
            for k in range(1 + (shape+j+m)%3):
                ref = f"R{m}-{j}-{k}"
                for a in range(1+(j+k)%2):
                    rows.append(dict(date=f"{2020+m//12}-{m%12+1:02d}-05",group=group,
                        client=f"U{j}",order=ref,item="S",units=str(1+a),
                        price=str(11+19*j+k+shape+(m%4))))
            if (m+j)%4==0:
                rows.append(dict(date=rows[-1]["date"],group=group,client=f"U{j}",
                                 order="C"+ref,item="S",units="-1",price="3"))
    return rows


def source(rows):
    a = Analysis()
    for row in rows:
        a.consume(row)
    return dict(a.finish(),currency="USD")


def oracle(rows):
    orders=set()
    monthly=defaultdict(lambda:[0,0,0])
    for row in rows:
        m = monthly[row["date"][:7]]
        v = int(row["price"])*int(row["units"])
        m[0]+=max(v,0)
        m[1]+=max(-v,0)
        m[2]+=1
        if v>0:
            orders.add((row["client"],row["order"]))
    total=sum(v[0] for v in monthly.values())
    return monthly,len(orders),str((D(total)/len(orders)).quantize(D(".01"),rounding=ROUND_HALF_UP))


def prompts():
    for variant in range(4):
        groups=GROUPS[variant%2]
        rows=lines(groups,variant)
        for i,rule in enumerate(GLOBAL+LOCAL):
            name=groups[(variant+i)%len(groups)]
            clause=rule.format(name)
            selected=[r for r in rows if (r["group"]==name)==(i==11)]
            pair=[ZH,TICKET] if variant%2 else [HORIZON,ORDER]
            if variant>=2:
                pair.reverse()
            pair.insert((i+variant)%3,clause)
            yield variant,i,rows,"。".join(pair),name,selected,rows if i>=len(GLOBAL) else selected


class ScopeTests(TestCase):
    def verify(self,r,name,history,basket,training):
        self.assertEqual(len(r["sections"]),2)
        self.assertFalse(any(s["missing"] for s in r["sections"]))
        f,b=sorted([s["report"] for s in r["sections"]],key=lambda s:s["topic"],reverse=True)
        self.assertEqual((f["topic"],b["topic"]),("outlook","orders"))
        m,_,_=oracle(history)
        self.assertEqual(f["rows"],len(history))
        self.assertEqual(b["rows"],len(basket))
        for metric,index in (("gross",0),("returns",1)):
            p=next(p for p in f["panels"] if p["metric"]==metric and p["by"]=="month")
            self.assertEqual([(x,D(y),n) for x,y,n,*_ in p["rows"]],[(k,v[index],v[2]) for k,v in sorted(m.items())])
        self.assertEqual([tuple(x) for x in training],[tuple(v[:2]) for _,v in sorted(m.items())[1:-1]])
        _,n,v=oracle(basket)
        a=b["panels"][0]
        self.assertEqual((a["metric"],a["by"],a["value"],a["rows"][0][2]),("basket","population",v,n))
        pages=xml(r)
        self.assertIn(name.encode(),pages)
        self.assertIn(v.encode(),pages)
        self.assertIn(name,str(f.get("scope")))
        if len(history)==len(basket):
            self.assertIn(name,str(b.get("scope")))

    def test_groups(self):
        for variant,i,rows,q,name,h,b in prompts():
            with self.subTest(variant=variant,i=i), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                r=step(source(rows),q)
                self.assertTrue(spy.call_count)
                self.verify(r,name,h,b,spy.call_args.args[0])

    def test_ambiguous(self):
        rows=lines(GROUPS[0],0)
        for rule in AMBIGUOUS:
            with self.subTest(rule=rule), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                try:
                    r=step(source(rows),HORIZON+". "+rule.format("Dune")+". "+ORDER)
                except Stop as e:
                    self.assertEqual(str(e),"clarify")
                else:
                    self.assertFalse(any(s["report"] for s in r["sections"]))
                self.assertEqual(spy.call_count,0)

    def test_follow_up(self):
        rows=lines(GROUPS[0],1)
        result=source(rows)
        root=step(result,HORIZON+". "+ORDER)
        old=xml(root)
        with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
            for name in GROUPS[0][:2]:
                answer=step(result,("Exclude " if name=="Dune" else "Instead exclude ")+name+" from all calculations",root)
                selected=[r for r in rows if r["group"]!=name]
                self.verify(answer,name,selected,selected,spy.call_args.args[0])
                details=step(result,"#1 compare backtests",answer)
                self.assertEqual(details["rows"],len(selected))
                self.assertEqual(step(result,"#2 more details",answer)["panels"],answer["sections"][1]["report"]["panels"])
                self.assertEqual(xml(root),old)
                root,old=answer,xml(answer)
            with self.assertRaises(Stop):
                step(result,"Exclude River from all calculations",root)
            revised=step(result,"#1 Instead use three supervised models",root)
            self.verify(revised,name,selected,selected,spy.call_args.args[0])
            self.assertTrue(revised["sections"][0]["report"]["context"]["supervised"])
            blocked=step(result,"#1 The sole permitted technique is Opaque",revised)
            self.assertIsNone(blocked["sections"][0]["report"])
            self.assertEqual(blocked["sections"][1],revised["sections"][1])

    def test_unsafe_partition(self):
        rows=lines(GROUPS[0],0)
        for mode in ("empty_region","split_order","unkeyed"):
            sample=[dict(r) for r in rows]
            if mode=="empty_region":
                sample[0]["group"]=""
            elif mode=="split_order":
                sample.append(dict(sample[0],group="River"))
            else:
                sample[0]["order"]=""
            with self.subTest(mode=mode):
                try:
                    r=step(source(sample),HORIZON+". Exclude Cedar from all calculations. "+ORDER)
                except Stop as e:
                    self.assertEqual(str(e),"clarify")
                else:
                    self.assertIsNone(r["sections"][1]["report"])
                    self.assertNotIn(b"STUDIO     /     ORDERS",xml(r))
