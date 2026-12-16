"""Freeze new synthetic inputs and a separate private intent key before development."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint,month,put,rng

ROOT = Path("eval/datasets/conversion-v9")
DOMAINS = ("办结 受理 higher","返修 出厂 lower","入驻 申请 higher",
           "爽约 挂号 lower","妥投 揽件 higher","退件 送达 lower")
FAMILIES = ("assume","inverse","both","events","heterogeneous","conflict","missing",
            "partial","correct","impossible","capacity","invalid","revoke","expiry")


def draw(domain,family):
    event,base,side = domain.split()
    a,b,m,u,c = rng.sample(["v_"+chr(i) for i in range(97,123)],5)
    anchor = date(rng.randint(2022,2026),rng.randint(1,12),17)
    periods = [month(anchor,i) for i in (2,1)]
    names = {a:[event],b:[base]}
    approved = family in ("heterogeneous","conflict","partial","capacity","revoke","expiry")
    if approved:
        names.update({m:["核准作业分钟"],u:["核准调整次数"]})
    if family=="capacity":
        names[c] = ["调整次数上限"]
    groups = rng.sample(["g_"+chr(i) for i in range(97,123)],4)
    scale = rng.randint(1,4)
    rows = []
    goal = rng.choice([72,77,82])
    for g,short,minutes,units,cap in zip(groups,[2,4,4,0],[120,90,45,30],[2,3,1,1],[5,2,4,0]):
        for i,p in enumerate(periods):
            n = 20*scale+1
            v = (n*goal+99)//100-(short*scale if i else rng.randint(0,4)*scale)
            if side=="lower":
                v = n-v
            values = {a:v,b:n}
            if approved:
                count = 0 if family=="partial" and short==2 and i else units
                values[m] = (minutes if i else minutes+7) if count else 0
                values[u] = count
            if c in names:
                values[c] = cap*scale
            rows.append(dict(period=p,group=g,**values))
    rng.shuffle(rows)
    h = 6*scale
    shared = rng.choice([f"共{h}小时",f"合计{60*h}分钟"])
    rate = rng.choice(["每次要1小时","每件耗时60分钟"])
    ask = rng.choice(["哪些组能达标","最多能让几组达标"])
    # Key fields are normalized independently of the displayed word order.
    turns = [["start","上月环比"+base+"中"+event+"比例"]]
    keys = []
    def add(text,minutes=60*h,assumption=None,group=None,events=None,each=None,policy=None,
            issue=None,action="start"):
        turns.append([action,text])
        keys.append(dict(limits={k:str(v) for k,v in dict(pool_minutes=minutes,group_minutes=group,
                        pool_count=events,group_count=each).items() if v is not None},
                        assumption=assumption,policy=policy,issue=issue))
    if family=="assume":
        add(rate+"，"+shared+"，"+ask,assumption="60")
    if family=="inverse":
        add(f"每小时能做3次，共{h}小时，"+ask,assumption="20")
    if family=="both":
        add(shared+f"，每组最多{3*scale}小时，"+rate+"，"+ask,
            assumption="60",group=180*scale)
    if family=="events":
        add(rate+"，"+shared+f"，每组上限{4*scale}次，总共最多{5*scale}次，"+ask,
            assumption="60",events=5*scale,each=4*scale)
    if family in ("heterogeneous","capacity","partial","revoke","expiry"):
        add(shared+"，"+ask,issue="incomplete" if family=="partial" else None)
        if family in ("revoke","expiry"):
            add("总工时改成2小时",action=family)
    if family=="conflict":
        add(f"假设每次要2小时，{shared}，"+ask,assumption="120",issue="conflict")
        add("按核准数据算",assumption="120",policy="approved")
        add("只按我的假设算",assumption="120",policy="assumption")
    if family=="missing":
        add(shared+"，"+ask,issue="conversion")
        add("那按每次90分钟算",assumption="90")
    if family=="correct":
        add(f"每次要1.5小时，{shared}，"+ask,assumption="90")
        add(f"总工时改为{h+1}小时",minutes=(h+1)*60,assumption="90")
        add("更正，每次改成45分钟",minutes=(h+1)*60,assumption="45")
    if family=="impossible":
        add("共59分钟，每次30分钟，"+ask,minutes=59,assumption="30")
    if family=="invalid":
        add("每次0小时，"+shared+"，"+ask,issue="rate")
    return dict(terms=names,pair=[a,b],periods=periods,rows=rows,as_of=anchor.isoformat(),
                target=[side,goal if side=="higher" else 100-goal],turns=turns,
                capacity=c if c in names else None,effort=[m,u] if approved else None),keys


if __name__=="__main__":
    batch = [draw(d,k) for d in DOMAINS for k in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,j) for i in range(len(cases)) for j in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-sem09-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    paths = [Path("scripts/conversion_sample.py"),ROOT/"judge.py",Path("docs/conversion-v9.md"),
             Path("scripts/freeze_intent.py")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
