"""Seal a fresh cross-domain workload and separate the hidden intent key."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint,month,put,rng

ROOT = Path("eval/datasets/joint-v14")
DOMAINS = ("履约 预订 higher","退换 售出 lower","完课 选课 higher",
           "漏扫 出库 lower","签收 发运 higher","流失 开户 lower")
FAMILIES = ("short","joint","synergy","opposite","ease","three","correct","ambiguous","conflict",
            "selected","assume","pin","capacity","tie","none","expiry","revoke","repeated")
JOINT = ("各组用时增加10%，同时共享工时减少10%","共享上限降低10%，各组耗时增加10%",
         "各组耗时上涨10%，共享工时上限下降10%")
BRIEF = "只说最稳的方案和原因"


def draw(domain,kind):
    event,base,side = domain.split()
    a,b,m,u,c = rng.sample(["f_"+chr(i) for i in range(97,123)],5)
    anchor = date(rng.randint(2022,2026),rng.randint(1,12),17)
    periods = [month(anchor,i) for i in (2,1)]
    labels = rng.sample(["g_"+chr(i) for i in range(97,123)],5)
    names = {a:[event],b:[base],m:["核准作业分钟"],u:["核准调整次数"]}
    if kind=="capacity":
        names[c] = ["核准次数上限"]
    target = rng.choice([66,73,82,89])
    scale = rng.randint(1,4)
    gaps = [5,3,2,1,2]
    times = [rng.randint(2,5),rng.choice([8,9,10]),11,13,11]
    if kind in ("synergy","tie"):
        times[1] = 9 if kind=="synergy" else 11
    count,pool,local = 6,8*scale,6*scale
    limits = dict(pool_minutes=pool,group_minutes=local,pool_count=count)
    rows = []
    for g,d,t in zip(labels,gaps,times):
        for j,p in enumerate(periods):
            n = rng.randint(2,6)*10+1
            v = (target*n+99)//100-(d if j else rng.randrange(5))
            values = {a:v if side=="higher" else n-v,b:n,m:t*scale if j else t+1,u:d}
            if c in names:
                values[c] = 0 if d==3 else 6
            rows.append(dict(period=p,group=g,**values))
    rng.shuffle(rows)
    guess = 3*scale if kind in ("conflict","selected","assume") else None
    setup = [f"共{pool}分钟",f"每组最多{local}分钟",f"总共最多{count}次"]
    if guess:
        setup.append(f"每次要{guess}分钟")
    rng.shuffle(setup)
    turns = [["start","上月环比"+base+"中"+event+"比例"],["start","，".join(setup)+"，哪些组能达标"]]
    selected = {"selected":"approved","assume":"assumption"}.get(kind)
    if selected:
        turns.append(["start","按核准数据算" if selected=="approved" else "只按我的假设算"])
    pin = kind=="pin"
    turns.append(["start",("保留方案1，" if pin else "")+"最少还要增加多少分钟才能再多一组达标"])
    turns.append(["start","允许同时调整共享和每组上限吗"])
    x,y = (21,11) if kind=="ease" else (24,13)
    x,y = x*scale,y*scale
    turns.append(["start",f"共享上限{x}分钟，每组上限{y}分钟，能达标吗"])
    questions = []
    def ask(text,delta=(10,-10,0),view="summary",clarify=None,action="start"):
        turns.append([action,text])
        questions.append(dict(delta=list(delta),view=view,clarify=clarify))
    if kind=="conflict":
        ask(rng.choice(JOINT),clarify="sensitivity_source")
    elif kind in ("short","tie"):
        ask(BRIEF,(0,0,0),"brief")
        ask("展开复核",(0,0,0),"detail")
    elif kind=="ambiguous":
        ask("用时增加10%，另一项减少5%",clarify="joint_scope")
    elif kind=="opposite":
        ask("共享工时增加10%，每组上限也增加10%，各组用时增加10%",(10,10,10))
    elif kind=="ease":
        ask("各组耗时缩短20%，共享上限减少10%，逐组上限提高10%",(-20,-10,10))
        ask("展开复核",(-20,-10,10),"detail")
    elif kind=="three":
        ask("每组上限提高25%，各组用时增加20%，共享上限提高5%",(20,5,25))
    elif kind=="none":
        ask("用时增加50%，共享上限降低40%",(50,-40,0))
        ask(BRIEF,(50,-40,0),"brief")
    else:
        ask(rng.choice(JOINT))
        if kind in ("joint","synergy"):
            ask(BRIEF,view="brief")
            ask("展开复核",view="detail")
        if kind=="correct":
            ask("更正，共享工时改为增加5%",(10,5,0))
            ask("用时改为减少10%，其余不变",(-10,5,0))
        if kind=="repeated":
            ask("共享上限增加5%，共享上限减少10%",clarify="joint_conflict")
            ask("展开复核",view="detail")
        if kind in ("expiry","revoke"):
            ask("展开复核",view="detail",action=kind)
    if kind not in ("conflict","expiry","revoke"):
        ask("再核验原候选",view="restore")
    return dict(terms=names,pair=[a,b],periods=periods,rows=rows,turns=turns,as_of=anchor.isoformat(),
                target=[side,target if side=="higher" else 100-target],effort=[m,u],
                capacity=c if c in names else None),dict(limits=limits,assumption=guess,selected=selected,
                pin=pin,totals=[x,y],questions=questions)


if __name__=="__main__":
    batch = [draw(d,k) for d in DOMAINS for k in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,j) for i in range(len(cases)) for j in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-sem14-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    paths = [Path("scripts/joint_sample.py"),ROOT/"judge.py",Path("docs/joint-v14.md"),
             Path("scripts/freeze_intent.py")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
