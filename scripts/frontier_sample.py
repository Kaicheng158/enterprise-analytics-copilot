"""Seal a fresh cross-domain workload and separate the hidden intent key."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint,month,put,rng

ROOT = Path("eval/datasets/frontier-v11")
DOMAINS = ("归档 建档 higher","失效 激活 lower","验收 送检 higher",
           "返工 完工 lower","签约 洽谈 higher","退订 订阅 lower")
FAMILIES = ("trade","ties","keep","pin","absolute","count","capacity","unknown",
            "conflict","selected","assume","priority","deny","ambiguous","revoke","expiry")
BOTH = ("如果共享和每组上限都能调呢","允许同时提高总工时和单组工时上限，有哪些方案",
        "每组上限和共享额度一起调，分别至少加多少分钟")


def draw(domain,kind):
    event,base,side = domain.split()
    a,b,m,u,c = rng.sample(["f_"+chr(i) for i in range(97,123)],5)
    anchor = date(rng.randint(2022,2026),rng.randint(1,12),17)
    periods = [month(anchor,i) for i in (2,1)]
    labels = rng.sample(["g_"+chr(i) for i in range(97,123)],4)
    names = {a:[event],b:[base],m:["核准作业分钟"],u:["核准调整次数"]}
    if kind=="capacity":
        names[c] = ["核准次数上限"]
    scale = rng.choice([1,2,3])
    target = rng.choice([63,72,85,91])
    gaps = [4,2,2,1]
    times = [1,4,4,6]
    count = 5
    pool,local = rng.choice([4,5,6]),3
    if kind=="ties":
        times = [1,4,4,4]
        count = 4
    if kind in ("pin","keep"):
        pool,local = 4,4
    if kind=="count":
        count,local = 2,4
    if kind=="absolute":
        count = 8
    limits = dict(pool_minutes=pool*scale,group_minutes=local*scale,pool_count=count)
    rows = []
    for g,d,t in zip(labels,gaps,times):
        for j,p in enumerate(periods):
            n = rng.randint(2,6)*10+1
            v = (target*n+99)//100-(d if j else rng.randrange(5))
            values = {a:v if side=="higher" else n-v,b:n,m:t*scale if j else t+1,u:d}
            if kind=="unknown" and d==4 and j:
                values[m] = values[u] = 0
            if c in names:
                values[c] = 0 if d<=2 else 5
            rows.append(dict(period=p,group=g,**values))
    rng.shuffle(rows)
    guess = 2*scale if kind in ("conflict","selected","assume") else None
    setup = [f"共{pool*scale}分钟",f"每组最多{local*scale}分钟",f"总共最多{count}次"]
    if guess:
        setup.append(f"每次要{guess}分钟")
    rng.shuffle(setup)
    turns = [["start","上月环比"+base+"中"+event+"比例"],["start","，".join(setup)+"，哪些组能达标"]]
    selected = {"selected":"approved","assume":"assumption"}.get(kind)
    if selected:
        turns.append(["start","按核准数据算" if selected=="approved" else "只按我的假设算"])
    prior = {"keep":"保留原分配，再多一组达标最少加多少分钟",
             "pin":"保留方案2，再多一组达标最少加多少分钟",
             "absolute":"要让新增达标组达到三组，共享上限至少加多少分钟"}
    turns.append(["start",prior.get(kind,"最少还要增加多少分钟才能再多一组达标")])
    questions = []
    def ask(text,preference=None,clarify=False,action="start"):
        turns.append([action,text])
        questions.append(dict(preference=preference,clarify=clarify))
    if kind=="deny":
        ask("不能同时调共享和每组上限，先别调整",clarify=True)
    elif kind=="ambiguous":
        ask("能一起调整上限吗",clarify=True)
    else:
        ask(rng.choice(BOTH))
        if kind=="priority":
            ask("优先少加共享工时",preference="pool_minutes")
            ask("改为优先少加每组工时",preference="group_minutes")
            ask("取消偏好")
        if kind in ("expiry","revoke"):
            ask(rng.choice(BOTH),action=kind)
    return dict(terms=names,pair=[a,b],periods=periods,rows=rows,turns=turns,as_of=anchor.isoformat(),
                target=[side,target if side=="higher" else 100-target],effort=[m,u],
                capacity=c if c in names else None),dict(limits=limits,assumption=guess,selected=selected,
                keep=kind in ("keep","pin"),option=2 if kind=="pin" else None,
                absolute=3 if kind=="absolute" else None,questions=questions)


if __name__=="__main__":
    batch = [draw(d,k) for d in DOMAINS for k in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,j) for i in range(len(cases)) for j in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-sem11-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    paths = [Path("scripts/frontier_sample.py"),ROOT/"judge.py",Path("docs/frontier-v11.md"),
             Path("scripts/freeze_intent.py")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
