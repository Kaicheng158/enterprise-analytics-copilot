"""Synthetic spoken transfers. Generate the private key separately from the runner."""
from pathlib import Path
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint,put,rng
from scripts.joint_sample import draw as setup

ROOT = Path("eval/datasets/spoken-v15")
DOMAINS = ("复检 送检 lower 件","结案 受理 higher 案","撤单 下单 lower 单",
           "归档 建档 higher 份","返修 完工 lower 台","通过 参评 higher 项")
FAMILIES = ("direct","reverse","local","efficiency","duration","rate","restore","cancel","replace",
            "after_cancel","repeat","edit","conflict","negative","unclear","switch","revoke",
            "expiry","capacity","pin")


def draw(domain,kind):
    terms,unit = domain.rsplit(" ",1)
    base = {"switch":"selected","pin":"pin","capacity":"capacity","local":"assume"}.get(kind,"joint")
    case,key = setup(terms,base)
    turns = case["turns"]
    del turns[-len(key["questions"]):]
    key["questions"] = []
    x,y = rng.sample([5,10,15,20],2)
    def pct(v):
        return rng.choice({5:["半成","5％"],10:["一成","百分之十"],15:["一成半","15%"],
                           20:["两成","二成","百分之二十"]}[v])
    amount,budget = pct(x),pct(y)
    one = rng.choice(["每"+unit,"每次","每个"+unit])
    time = one+rng.choice(["耗时","用时","所需时间"])
    pool = rng.choice(["大家可用的总时间","总工时上限","共享时间预算","总共可用的工时"])
    less = rng.choice(["也少","下调","减少","缩减"])
    more = rng.choice(["多","延长","增加"])
    connect = rng.choice(["，同时","，","并且","，而"])
    slow = one+rng.choice(["都慢","慢了","变慢"])+amount+connect+pool+less+budget
    ask = rng.choice(["还能保住哪两组","哪些组合还能达标","可以保留哪些组合"])
    active = (x,-y,0)
    def add(text,task="compute",delta=active,action="start"):
        turns.append([action,text])
        key["questions"].append(dict(task=task,delta=[str(z) for z in delta]))
    explicit = time+more+amount+connect+pool+less+budget
    if kind in ("direct","capacity","pin"):
        add(rng.choice(["如果","假如",""])+explicit+"，"+ask+"？")
    elif kind=="reverse":
        add(pool+"增加"+budget+connect+time+"缩短"+amount,delta=(-x,y,0))
    elif kind=="local":
        add("每组工时上限减少"+budget+connect+time+more+amount,delta=(x,0,-y))
    elif kind=="efficiency":
        add("每小时产出下降"+amount+connect+pool+less+budget,"rate_calc")
    elif kind=="negative":
        add("不要把"+time+"增加"+amount+"，"+pool+less+budget,"refuse")
    elif kind=="unclear":
        add(time+more+amount+"，另外那个也少"+budget,"refuse")
    elif kind=="conflict":
        add(explicit+"，"+pool+"增加"+budget,"refuse")
    else:
        if kind=="cancel":
            add(explicit)
        add("如果"+slow+"，"+ask+"？","ask")
        if kind=="duration":
            add(rng.choice(["指单件耗时","我是说每次用时","按耗时算"]))
        if kind=="rate":
            add(rng.choice(["按效率算","指单位时间产出","我说的是每小时产量"]),"rate_calc")
        if kind in ("cancel","after_cancel"):
            add(rng.choice(["取消","算了","取消这次修改"]),"cancel")
            if kind=="cancel":
                add("展开复核","inspect")
            else:
                add("按耗时算","refuse")
        if kind=="edit":
            add("更正，"+pool+"增加"+budget,"ask")
            add("按耗时算",delta=(x,y,0))
        if kind=="replace":
            add("更正，"+time+"减少"+budget,delta=(-y,-y,0))
        if kind=="repeat":
            add("就照那个算","ask")
            add("按效率算","rate_calc")
        if kind=="switch":
            add("只按我的假设算","switch")
            add("按耗时算","refuse")
            add("再核验原候选","refuse")
        if kind in ("revoke","expiry"):
            add("按耗时算","stop",action=kind)
            add("再核验原候选","refuse")
    if kind not in ("revoke","expiry","switch"):
        add(rng.choice(["再核验原候选","回到原案"]),"restore")
    return case,key


if __name__=="__main__":
    batch = [draw(d,k) for d in DOMAINS for k in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,j) for i in range(len(cases)) for j in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-sem15-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    paths = [Path("scripts/spoken_sample.py"),ROOT/"judge.py",Path("docs/spoken-v15.md"),
             Path("scripts/freeze_intent.py"),Path("scripts/joint_sample.py"),
             Path("eval/datasets/joint-v14/judge.py")]
    put(ROOT/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                              inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
