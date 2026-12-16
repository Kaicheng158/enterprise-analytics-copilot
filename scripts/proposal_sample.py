"""Seal a fresh cross-domain workload and separate the hidden intent key."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint,month,put,rng

ROOT = Path("eval/datasets/proposal-v12")
DOMAINS = ("回访 预约 higher","漏检 抽查 lower","复购 到店 higher",
           "逾期 借阅 lower","回收 投放 higher","报损 入库 lower")
FAMILIES = ("minimum","ties","small","wide","absolute","follow","pin","count","capacity",
            "conflict","cross","selected","assume","unknown","ambiguous","expiry","revoke","stale")
ASK = ("能不能把两个方案里最小的增量合在一起","各取最小值能达标吗","把两个上限的最小增量拼起来行吗")


def draw(domain,kind):
    event,base,side = domain.split()
    a,b,m,u,c = rng.sample(["f_"+chr(i) for i in range(97,123)],5)
    anchor = date(rng.randint(2022,2026),rng.randint(1,12),17)
    periods = [month(anchor,i) for i in (2,1)]
    labels = rng.sample(["g_"+chr(i) for i in range(97,123)],4)
    names = {a:[event],b:[base],m:["核准作业分钟"],u:["核准调整次数"]}
    if kind=="capacity":
        names[c] = ["核准次数上限"]
    target = rng.choice([61,74,79,88])
    small,mid = rng.randint(1,3),rng.randint(6,9)
    high = rng.randint(mid+1,2*mid-small-1)
    gaps = [5,3,2,1]
    times = [small,mid,mid,high]
    count,pool,local = 6,mid+1,mid-1
    if kind=="ties":
        times[-1],count = mid,5
    if kind in ("pin","count"):
        pool,local = mid,mid
    if kind=="count":
        count = 2
    limits = dict(pool_minutes=pool,group_minutes=local,pool_count=count)
    rows = []
    for g,d,t in zip(labels,gaps,times):
        for j,p in enumerate(periods):
            n = rng.randint(2,6)*10+1
            v = (target*n+99)//100-(d if j else rng.randrange(5))
            values = {a:v if side=="higher" else n-v,b:n,m:t if j else t+1,u:d}
            if kind=="unknown" and d==5 and j:
                values[m] = values[u] = 0
            if c in names:
                values[c] = 0 if d<5 else 5
            rows.append(dict(period=p,group=g,**values))
    rng.shuffle(rows)
    guess = 2 if kind in ("conflict","cross","selected","assume") else None
    setup = [f"共{pool}分钟",f"每组最多{local}分钟",f"总共最多{count}次"]
    if guess:
        setup.append(f"每次要{guess}分钟")
    rng.shuffle(setup)
    turns = [["start","上月环比"+base+"中"+event+"比例"],["start","，".join(setup)+"，哪些组能达标"]]
    selected = {"selected":"approved","assume":"assumption"}.get(kind)
    if selected:
        turns.append(["start","按核准数据算" if selected=="approved" else "只按我的假设算"])
    pin = kind=="pin"
    turns.append(["start",("保留方案2，" if pin else "")+"最少还要增加多少分钟才能再多一组达标"])
    turns.append(["start","允许同时调整共享和每组上限吗"])
    if kind=="minimum":
        turns.extend([["start","优先少加共享工时"],["start","取消偏好"]])
    questions = []
    def ask(text,totals=None,clarify=None,action="start"):
        turns.append([action,text])
        questions.append(dict(totals=totals,clarify=clarify))
    if kind=="ambiguous":
        ask("如果加3分钟能达标吗",clarify="candidate_scope")
    elif kind in ("cross","conflict"):
        ask("核准的共享和假设的每组最小值能合用吗" if kind=="cross" else rng.choice(ASK),
            clarify="candidate_source")
    elif kind=="unknown":
        ask(rng.choice(ASK),clarify="candidate_evidence")
    elif kind=="stale":
        turns.append(["start",f"总工时改为{pool+1}分钟"])
        ask(rng.choice(ASK),clarify="candidate_context")
    elif kind=="absolute":
        ask(f"共享上限{2*mid}分钟，每组上限{mid}分钟，能达标吗",[2*mid,mid])
    elif kind=="follow":
        ask("共享加1分钟，每组加1分钟，行吗",[pool+1,local+1])
        ask(f"在刚才基础上，共享再加{mid-2}分钟呢",[2*mid,mid])
    elif kind in ("small","wide","capacity","count"):
        x,y = (rng.randint(0,2),0) if kind=="small" else (3*mid,2*mid)
        ask(f"每组加{y}分钟，共享加{x}分钟，够吗",[pool+x,local+y])
    else:
        ask(rng.choice(ASK))
        if kind in ("expiry","revoke"):
            ask("共享加2分钟，每组加3分钟，能达标吗",action=kind)
    return dict(terms=names,pair=[a,b],periods=periods,rows=rows,turns=turns,as_of=anchor.isoformat(),
                target=[side,target if side=="higher" else 100-target],effort=[m,u],
                capacity=c if c in names else None),dict(limits=limits,assumption=guess,selected=selected,
                option=2 if pin else None,questions=questions)


if __name__=="__main__":
    batch = [draw(d,k) for d in DOMAINS for k in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,j) for i in range(len(cases)) for j in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-sem12-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    paths = [Path("scripts/proposal_sample.py"),ROOT/"judge.py",Path("docs/proposal-v12.md"),
             Path("scripts/freeze_intent.py")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
