"""Private one-shot draw of synthetic resource scenarios, independent of runtime."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint, month, put, rng

ROOT = Path("eval/datasets/resources-v8")
DOMAINS = ("签收 发运 higher", "报废 加工 lower", "激活 开户 higher",
           "退订 订阅 lower", "合格 抽样 higher", "失联 跟进 lower")
FAMILIES = ("pool","each","switch","choice","zero","blocked","missing","capacity",
            "value","hours","scope","wrong_direction","revoke","expiry")


def draw(domain,kind):
    event,base,side = domain.split()
    a,b,c = rng.sample(["v_"+chr(i) for i in range(97,123)],3)
    now = date(rng.randint(2021,2026),rng.randint(1,12),16)
    periods = [month(now,n) for n in (2,1)]
    scale = rng.randint(1,5)
    budget = (0 if kind=="zero" else 1 if kind=="blocked" else 6)*scale
    capacity = c if kind in {"capacity","blocked","revoke","value","hours","expiry","zero"} else None
    target = rng.choice([65,70,75,80])
    words = {a:[event],b:[base]}
    if capacity:
        words[c] = ["调整上限"]
    rows = []
    groups = rng.sample(["g_"+chr(i) for i in range(97,123)],4)
    for g,short,ceiling in zip(groups,[2,4,4,-1],[3,1,5,0]):
        size = rng.choice([20,40,60])
        for p,offset in zip(periods,[rng.choice([-2,2]),0]):
            v = size*target//100-short+offset
            values = {a:(v if side=="higher" else size-v)*scale,b:size*scale}
            if capacity:
                values[c] = ceiling*scale
            rows.append(dict(period=p,group=g,**values))
    rng.shuffle(rows)
    change = "多" if side=="higher" else "少"
    wrong = "少" if side=="higher" else "多"
    explicit = rng.choice(["所有组合计","总共","共享上限是"])
    pool = rng.choice([f"如果只能{change}{event}{budget}次，哪几组能达标",
                       f"{explicit}{budget}次调整机会，哪些组能达到目标"])
    each = f"每组最多{budget}次，谁能达标"
    value = rng.choice(["哪个组最值得投入资源","资源应该优先投给谁"])
    questions = {
        "pool":[pool],"each":[each],"switch":[pool,each,"那改成合计"+str(2*scale)+"次呢"],
        "choice":[pool,"想让尽量多的组达标","那净收益呢"],
        "zero":[pool],"blocked":[pool],"missing":[pool],"capacity":[pool,"最多能让几组达标"],
        "value":[value,pool],"hours":[f"合计只有{budget}工时，哪些组能达标",pool],
        "scope":[f"只算北区，总共{budget}次能达标吗"],
        "wrong_direction":[f"最多{wrong}{event}{budget}次，谁能达标"],
        "revoke":[pool,value],"expiry":[pool,"最多能让几组达标"],
    }[kind]
    turns = [["start","上月环比"+base+"中"+event+"比例"]]+[["start",q] for q in questions]
    if kind in ("revoke","expiry"):
        turns[-1][0] = kind
    policy = None if kind=="missing" else [side,target if side=="higher" else 100-target]
    return dict(terms=words,capacity=capacity,pair=[a,b],rows=rows,periods=periods,
                target=policy,as_of=now.isoformat(),turns=turns),dict(kind=kind,limit=budget,scale=scale)


if __name__=="__main__":
    batch = [draw(domain,kind) for domain in DOMAINS for kind in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,r) for i in range(len(cases)) for r in range(3)]
    rng.shuffle(order)
    root = Path(mkdtemp(prefix="eac-sem08-"))
    put(root/"input.json",dict(cases=cases,order=order))
    put(root/"key.json",keys)
    paths = [Path("scripts/resources_sample.py"),ROOT/"judge.py",Path("docs/resources-v8.md"),
             Path("scripts/freeze_intent.py")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(root/"input.json"),key=fingerprint(root/"key.json")))
    print(root)
