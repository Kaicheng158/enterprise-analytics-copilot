"""Seal a fresh cross-domain workload and separate the hidden intent key."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint,month,put,rng

ROOT = Path("eval/datasets/sensitivity-v13")
DOMAINS = ("上架 入仓 higher","弃单 下单 lower","签到 报名 higher",
           "差错 录入 lower","交付 立项 higher","拒付 请款 lower")
FAMILIES = ("drift","edge","tied","pool","local","ease","expand","range","pin","capacity",
            "conflict","selected","assume","unknown","ambiguous","probability","expiry","revoke")
ASK = ("如果各组用时都增加10%，哪些组合仍能达标","每组耗时上涨10%还能达标吗",
       "各组作业时间多10%，哪些方案还可行")


def draw(domain,kind):
    event,base,side = domain.split()
    a,b,m,u,c = rng.sample(["f_"+chr(i) for i in range(97,123)],5)
    anchor = date(rng.randint(2022,2026),rng.randint(1,12),17)
    periods = [month(anchor,i) for i in (2,1)]
    labels = rng.sample(["g_"+chr(i) for i in range(97,123)],5)
    names = {a:[event],b:[base],m:["核准作业分钟"],u:["核准调整次数"]}
    if kind=="capacity":
        names[c] = ["核准次数上限"]
    target = rng.choice([62,71,77,84])
    scale = rng.randint(1,4)
    gaps = [4,3,2,1,2]
    times = [rng.randint(2,4),rng.choice([7,8,9]),10,12,10]
    count,pool,local = 5,8*scale,6*scale
    limits = dict(pool_minutes=pool,group_minutes=local,pool_count=count)
    rows = []
    for g,d,t in zip(labels,gaps,times):
        for j,p in enumerate(periods):
            n = rng.randint(2,6)*10+1
            v = (target*n+99)//100-(d if j else rng.randrange(5))
            values = {a:v if side=="higher" else n-v,b:n,m:t*scale if j else t+1,u:d}
            if kind=="unknown" and d==4 and j:
                values[m] = values[u] = 0
            if c in names:
                values[c] = 0 if d==3 else 5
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
    x,y = (20,10) if kind in ("ease","expand") else (22,11 if kind=="tied" else 12)
    x,y = x*scale,y*scale
    turns.append(["start",f"共享上限{x}分钟，每组上限{y}分钟，能达标吗"])
    questions = []
    def ask(text,axis="demand",percent="10",clarify=None,action="start",interval=False):
        turns.append([action,text])
        questions.append(dict(axis=axis,percent=percent,clarify=clarify,interval=interval))
    if kind in ("conflict","unknown"):
        ask(rng.choice(ASK),clarify="sensitivity_source" if kind=="conflict" else "sensitivity_evidence")
    elif kind=="ambiguous":
        ask("如果增加10%会怎样",clarify="sensitivity_axis")
        ask("各组用时增加一点会怎样",clarify="sensitivity_amount")
    elif kind=="probability":
        ask("成功概率是多少",clarify="sensitivity_probability")
    elif kind=="pool":
        ask("共享工时上限减少10%，哪些组合还能达标","pool_minutes","-10")
    elif kind=="local":
        ask("每组工时上限降低10%，哪些组合还可行","group_minutes","-10")
    elif kind=="expand":
        ask("每组工时上限提高25%会怎样","group_minutes","25")
    elif kind=="ease":
        ask("如果各组耗时缩短20%呢",percent="-20")
    elif kind=="range":
        ask("各组用时上下浮动10%，最坏情况呢",interval=True)
    else:
        ask(rng.choice(ASK))
        if kind in ("edge","tied"):
            ask("那10.01%呢",percent="10.01")
            ask("那0%呢",percent="0")
        if kind in ("expiry","revoke"):
            ask(rng.choice(ASK),action=kind)
    if kind not in ("conflict","unknown","expiry","revoke"):
        ask("再核验原候选",axis="restore")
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
    folder = Path(mkdtemp(prefix="eac-sem13-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    paths = [Path("scripts/sensitivity_sample.py"),ROOT/"judge.py",Path("docs/sensitivity-v13.md"),
             Path("scripts/freeze_intent.py")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
