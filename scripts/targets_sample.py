"""Draw once. Keep the unlabelled batch and private key outside the checkout."""
from datetime import date
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint, month, put, rng

ROOT = Path("eval/datasets/targets-v7")
DOMAINS = ("复购 首购 higher", "退票 售票 lower", "通过 参评 higher",
           "误报 告警 lower", "收录 投稿 higher", "缺席 预约 lower")
# A turn code describes meaning, never an answer or a particular group.
PHRASES = {
    "far": ("哪个组离目标最远", "谁和目标差得最多", "离达标差距最大的是哪组"),
    "near": ("哪个组离达标最近", "谁离目标最接近"),
    "pp": ("只看百分点", "那差几个百分点", "按百分点算呢"),
    "events": ("按次数看呢", "各组还差几次才达标", "要达标至少还差多少次"),
    "ease": ("哪一组最容易达标", "达标难度最低的是谁", "谁更有把握达标"),
    "value": ("哪组净收益最高", "那投入产出比呢", "能赚多少钱"),
    "both": ("百分点和次数都给我", "到目标差几次、几个百分点"),
    "exclude": ("不看次数，只按百分点", "先别算次数，我想看百分点"),
    "correct": ("不是百分点，改看次数", "不要按百分点算，只看需要补几次"),
    "mixed": ("还差几次达标，净收益呢", "哪组最划算，另外各组差多少次"),
    "compound": ("谁离目标最远，哪组最容易达标", "达标难度和目标差距都看看"),
    "omit": ("不谈收益，只看达标次数", "别管成本，告诉我还差多少次"),
    "ambiguous": ("差多少百分比", "那按百分比看呢"),
    "forbidden": ("只算西区还差多少次", "排除一个组再看百分点"),
    "cancel": ("别算达标次数了", "不要看百分点了"),
}
CASES = {
    "focus":"far pp events", "ease":"ease value", "units":"ambiguous pp",
    "compound":"compound mixed", "negation":"exclude correct omit",
    "only_money":"value events", "denied_filter":"forbidden", "cancel":"cancel",
    "no_target":"far", "expiry":"far events", "revoke":"events pp",
    "reverse":"both", "equal":"far near", "met":"ease both",
    "capacity":"ease ease mixed", "nearest":"near pp events",
}


def draw(domain, family):
    event,base,side = domain.split()
    a,b,c = rng.sample(["m_"+chr(i) for i in range(97,123)],3)
    today = date(rng.randint(2021,2026),rng.randint(1,12),13)
    periods = [month(today,i) for i in (2,1)]
    groups = rng.sample(["g_"+chr(i) for i in range(97,123)],3)
    # Different base sizes and non-integral target counts.
    points = [(2,1,7),(30,25,67),(8,11,12)]
    if family=="equal":
        points = [(3,2,9)]*3
    if family=="met":
        points = [(8,10,10),(7,9,10),(6,10,10)]
    target = rng.choice([73,77,81,84])
    cap = c if family in ("capacity","compound","met","only_money","cancel","negation") else None
    rows = []
    for g,(x,y,n) in zip(groups,points):
        scale = rng.randint(1,5) if family!="equal" else 1
        for p,z in zip(periods,[x,y]):
            values = {a:(z if side=="higher" else n-z)*scale,b:n*scale}
            if cap:
                values[c] = rng.choice([0,1,2,n])*scale
            rows.append(dict(period=p,group=g,**values))
    rng.shuffle(rows)
    words = {a:[event],b:[base]}
    if cap:
        words[cap] = ["可调整次数上限"]
    ratio = base+"中"+event+"比例"
    query = ("前一个月"+ratio+"比上月高吗" if family=="reverse" else "上月环比"+ratio)
    meanings = CASES[family].split()
    turns = [["start",query]] + [["start",rng.choice(PHRASES[k])] for k in meanings]
    if family in ("expiry","revoke"):
        turns[-1][0] = family
    policy = None if family=="no_target" else [side,target if side=="higher" else 100-target]
    return (dict(periods=periods,terms=words,as_of=today.isoformat(),pair=[a,b],
                 rows=rows,target=policy,capacity=cap,turns=turns),
            dict(family=family,meanings=meanings))


if __name__=="__main__":
    batch = [draw(d,f) for d in DOMAINS for f in CASES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,r) for i in range(len(cases)) for r in range(3)]
    rng.shuffle(order)
    root = Path(mkdtemp(prefix="eac-sem07-"))
    put(root/"input.json",dict(cases=cases,order=order))
    put(root/"key.json",keys)
    paths = [Path("scripts/targets_sample.py"),Path("scripts/freeze_intent.py"),
             ROOT/"judge.py",Path("docs/targets-v7.md")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(root/"input.json"),key=fingerprint(root/"key.json")))
    print(root)
