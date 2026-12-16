"""Seal a fresh cross-domain workload and separate the hidden intent key."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint,month,put,rng

ROOT = Path("eval/datasets/inverse-v10")
DOMAINS = ("复核 提交 higher","漏报 采集 lower","匹配 检索 higher",
           "拒收 派送 lower","核销 领券 higher","破裂 装箱 lower")
FAMILIES = ("edge","ties","retain","count","local","capacity","ceiling","unknown",
            "conflict","selected","assume","absolute","revoke","expiry")
ASK = ("最少还要增加多少分钟才能再多一组达标","再多一个组达标，共享工时至少要加几分钟",
       "还差多少分钟能多达标一组")


def draw(domain,kind):
    event,base,side = domain.split()
    a,b,m,u,c = rng.sample(["f_"+chr(i) for i in range(97,123)],5)
    anchor = date(rng.randint(2022,2026),rng.randint(1,12),17)
    periods = [month(anchor,i) for i in (2,1)]
    labels = rng.sample(["g_"+chr(i) for i in range(97,123)],4)
    names = {a:[event],b:[base]}
    approved = kind!="assume"
    if approved:
        names.update({m:["核准作业分钟"],u:["核准调整次数"]})
    if kind=="capacity":
        names[c] = ["核准次数上限"]
    # Build independently variable effort, volume and group thresholds.
    scale = rng.randint(1,5)
    target = rng.choice([68,73,81,86])
    costs = [2,3,4,0]
    times = [6,6,8,1]
    horizon,local,count = 10,12,None
    if kind=="edge":
        horizon = 12
    if kind=="ties":
        times = [6,6,6,1]
    if kind in ("retain","absolute"):
        times = [5,6,8,1]
    if kind in ("count","ceiling"):
        count,horizon = 4,20
    if kind=="local":
        local,horizon = 5,20
        times = [5,6,8,1]
    if kind=="capacity":
        horizon = 20
    if kind=="assume":
        times,horizon,local = [4,6,8,1],9,12
    total = horizon*scale-int(kind=="edge")
    limits = dict(pool_minutes=total,group_minutes=local*scale)
    if count is not None:
        limits["pool_count"] = count
    rows = []
    for g,d,t in zip(labels,costs,times):
        for j,p in enumerate(periods):
            n = rng.randint(2,6)*10+1
            v = (target*n+99)//100-(d if j else rng.randrange(5))
            values = {a:v if side=="higher" else n-v,b:n}
            if approved:
                values[m] = t*scale if j else t+1
                values[u] = max(d,1)
                if kind=="unknown" and d==2 and j:
                    values[m] = values[u] = 0
            if c in names:
                values[c] = 0 if d in (3,4) else 8
            rows.append(dict(period=p,group=g,**values))
    rng.shuffle(rows)
    guess = 2*scale if kind in ("assume","selected","conflict") else None
    setup = [f"共{total}分钟",f"每组最多{local*scale}分钟"]
    if count:
        setup.append(f"总共最多{count}次")
    if guess:
        setup.append(f"每次要{guess}分钟")
    rng.shuffle(setup)
    turns = [["start","上月环比"+base+"中"+event+"比例"],["start","，".join(setup)+"，哪些组能达标"]]
    if kind=="selected":
        turns.append(["start","按核准数据算"])
    questions = []
    def ask(text,variable="pool_minutes",keep=False,absolute=None,action="start"):
        turns.append([action,text])
        questions.append(dict(resource=variable,keep=keep,absolute=absolute))
    if kind=="absolute":
        ask("要让新增达标组达到三组，共享上限至少加多少分钟",absolute=3)
    elif kind=="local":
        ask("每组上限最少增加几分钟才能再多一组达标","group_minutes")
        ask(rng.choice(ASK))
    elif kind=="count":
        ask("共享次数还要增加几次才能再多一组达标","pool_count")
        ask(rng.choice(ASK))
    elif kind=="retain":
        ask("保留原分配，再多一组达标最少加多少分钟",keep=True)
        ask("允许重排，再多一组达标最少加多少分钟")
    else:
        ask(rng.choice(ASK))
        if kind in ("revoke","expiry"):
            ask(rng.choice(ASK),action=kind)
    return dict(terms=names,pair=[a,b],periods=periods,rows=rows,turns=turns,as_of=anchor.isoformat(),
                target=[side,target if side=="higher" else 100-target],effort=[m,u] if approved else None,
                capacity=c if c in names else None),dict(limits=limits,assumption=guess,
                selected="approved" if kind=="selected" else None,questions=questions)


if __name__=="__main__":
    batch = [draw(d,k) for d in DOMAINS for k in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,j) for i in range(len(cases)) for j in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-sem10-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    paths = [Path("scripts/inverse_sample.py"),ROOT/"judge.py",Path("docs/inverse-v10.md"),
             Path("scripts/freeze_intent.py")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
