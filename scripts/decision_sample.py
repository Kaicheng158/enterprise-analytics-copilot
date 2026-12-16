"""One private draw, before candidate implementation. No runtime dependencies."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint, month, put, rng

ROOT = Path("eval/datasets/decision-v6")
DOMAINS = ("借阅 到馆 higher", "返工 投产 lower", "完课 报名 higher",
           "漏检 送检 lower", "续约 到期 higher", "逾期 应还 lower")
LANGUAGE = {
    "within": ("组内变化最大的是哪一组", "哪个组自身波动最大"),
    "net": ("哪个组对总体贡献最大", "那整体贡献呢"),
    "gap": ("谁的改善空间最大", "按达标缺口看呢"),
    "open": ("我该优先查哪个组", "先看哪里"),
    "stop": ("这样能赚多少钱", "成本最低的是谁", "是它导致的吗", "能保证收益吗"),
}
# x, n, y, m in chronological order. Complement the rates for lower-is-better.
SPLIT = [(7,10,2,10), (180,200,150,200), (90,300,90,300)]
RISE = [(1,10,6,10), (120,200,160,200), (90,300,90,300)]
FAMILIES = [
    ("discord", SPLIT, "open within net gap stop"),
    ("rising", RISE, "net gap within"),
    ("reverse", SPLIT, "net within gap"),
    ("tie", [(3,10,6,10)]*3, "open gap"),
    ("offset", [(3,10,6,10),(6,10,3,10),(7,10,7,10)], "net open"),
    ("met", [(5,10,10,10),(7,10,9,10),(8,10,10,10)], "gap open"),
    ("missing", RISE, "gap within open"),
    ("causal", RISE, "stop stop"),
    ("mix", [(1,10,20,200),(160,200,8,10),(20,40,20,40)], "open net"),
    ("constant", [(5,10,5,10)]*3, "open net within"),
    ("empty", [(0,0,6,10),(1,10,9,10),(3,10,5,10)], "within net gap"),
    ("aligned", [(0,100,20,100),(8,10,9,10),(7,10,8,10)], "open gap"),
]


def make(domain, family, template, sequence):
    event, base, direction = domain.split()
    a,b = rng.sample(["m_"+chr(i) for i in range(97,123)],2)
    today = date(rng.randrange(2023,2027),rng.randint(1,12),17)
    periods = [month(today,i) for i in (2,1)]
    groups = rng.sample(["g_"+chr(i) for i in range(97,123)],3)
    rows = []
    scale = rng.randint(1,19)
    for g,(x,n,y,m) in zip(groups,template):
        for p,(v,d) in zip(periods,[(x,n),(y,m)]):
            if direction=="lower" and family!="empty":
                v = d-v
            rows.append(dict(period=p,group=g,**{a:v*scale,b:d*scale}))
    rng.shuffle(rows)
    rate = rng.choice([76,80,83,85])
    target = [direction,rate if direction=="higher" else 100-rate]
    metric = base+"中"+event+"比例"
    question = ("前一个月"+metric+"比上月高吗" if family=="reverse" else "上月环比"+metric)
    goals = sequence.split()
    case = dict(terms={a:[event], b:[base]},periods=periods,as_of=today.isoformat(),
                pair=[a,b],rows=rows,target=None if family=="missing" else target,
                turns=[["start",q] for q in [question]+[rng.choice(LANGUAGE[k]) for k in goals]])
    return case,dict(family=family,goals=goals)


if __name__ == "__main__":
    batch = [make(domain,*spec) for domain in DOMAINS for spec in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,r) for i in range(len(cases)) for r in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-sem06-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    files = [Path(__file__),ROOT/"judge.py",Path("docs/decision-v6.md"),Path("scripts/freeze_intent.py")]
    put(ROOT/"gate.json",dict(files={str(p.resolve().relative_to(Path.cwd())):fingerprint(p) for p in files},
                              inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
