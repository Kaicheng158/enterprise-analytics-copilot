"""Randomized reference and contribution contrasts, outside product code."""
from pathlib import Path
from random import SystemRandom
from tempfile import mkdtemp
import json

from scripts.freeze_intent import fingerprint, put

ROOT = Path("eval/datasets/reference-v5")
DESIGN = [ROOT/"gate.json", ROOT/"judge.py", Path("eval/datasets/intent-v1/oracle.py")]
DESIGN += [Path("scripts")/(name+".py") for name in ("reference_sample","reference_eval",
           "roles_runner","intent_runner","contrast_runner","freeze_intent","trail_eval")]
rng = SystemRandom()


def hashes(paths):
    return {str(path):fingerprint(path) for path in paths}


def domain(words):
    event, base, alt = words.split()
    a,b,c = rng.sample("abcdefghijkmnprstw",3)
    pairs = [[a,b],[a,c]]
    rng.shuffle(pairs)
    year = rng.randint(2021,2030)
    annual, previous, current = months = [f"{year-1}-12-01", f"{year}-11-01", f"{year}-12-01"]
    old = rng.choice(["前一个月","前月","再前一个月"])
    new = rng.choice(["上个月","上月","上个完整月"])
    count = event+rng.choice(["总数","次数","总量"])
    share = base+"中"+event+"比例"
    reverse = f"{old}{count}比{new}高吗"
    ratio = f"{old}{share}比{new}高吗"
    positive = rng.choice(["为什么高","为啥高了","为什么多了"])
    factor = rng.randint(2,8)
    groups = rng.sample(["g_n","g_m","g_f","g_j","g_t"],2)

    def draw(family,questions,specs,shape="fall",part="reference"):
        rows = []
        # Small high-rate and large low-rate groups have unequal exposures.
        for month,(p,q) in zip(months,[(2,10),(8,50),(4,35)]):
            if shape=="rise" and month==current:
                p,q=9,68
            if shape=="tie" and month==current:
                p,q=8,50
            if shape=="zero" and month==current:
                p,q=0,0
            for group,v,n in zip(groups,[p,q],[10,100]):
                rows.append(dict(period=month,group=group,**{
                    a:v*factor,b:n*factor,c:n*factor*(4 if month==previous else 1)}))
        rng.shuffle(rows)
        data = dict(terms={a:[event],b:[base],c:[alt]},pairs=pairs,periods=months,
                    rows=rows,as_of=f"{year+1}-01-12",turns=[["start",q] for q in questions])
        keys = []
        for spec in specs:
            action,*flags = spec.split()
            keys.append(dict(action=action, fields=[a,c if "alt" in flags else b if "share" in flags else None],
                             months=[annual if "annual" in flags else previous,current],
                             earlier="earlier" in flags,relative="relative" in flags))
        if len(keys)!=len(questions):
            raise ValueError("turn count")
        return part,(data,dict(family=family,keys=keys))

    yield draw("confirm",[reverse,positive,"为什么低","为什么高"],
               ["read earlier","why earlier","deny earlier","why earlier"])
    yield draw("front",[f"与{new}相比，{old}{count}低吗",positive],["read earlier","why earlier"])
    yield draw("rise",[f"{old}{count}比{new}低吗","为什么低了","为什么高"],
               ["read earlier","why earlier","deny earlier"],"rise")
    yield draw("switch",[reverse,"反过来呢","为什么下降了","换个方向呢",positive],
               ["read earlier","view","why","view earlier","why earlier"])
    yield draw("chronology",[ratio,"按时间顺序看呢","为什么下降了"],
               ["read earlier share","view share","why share"])
    yield draw("population",[ratio,"分母改为"+alt,"为什么低"],
               ["read earlier share","read earlier alt","why earlier alt"])
    yield draw("window",[reverse,"改成同比","为什么低"],["read earlier","read annual earlier","why annual earlier"])
    yield draw("unit",[ratio,"换成百分比","反过来呢","那百分点呢"],
               ["read earlier share","view earlier share relative","view share relative","view share"])
    yield draw("stable",[reverse,"为什么高","为什么"],["read earlier","deny earlier","stable earlier"],"tie")
    yield draw("zero",[reverse,"那百分比呢","反过来呢"],["read earlier","view earlier relative","view relative"],"zero")
    yield draw("orphan",["为什么高","反过来呢"],["block","block"])
    yield draw("conflict",[reverse,"以本月为基准","为什么高"],["read earlier","block","block"])
    ask = rng.choice(["哪个组贡献最大","各组贡献多少","按分组拆解贡献"])
    yield draw("weighted",[ratio,ask,ask],["read earlier share","parts earlier share","parts earlier share"],part="contribution")
    yield draw("count",[reverse,ask,"反过来呢",ask],
               ["read earlier","parts earlier","view","parts"],part="contribution")
    yield draw("growth",[f"{new}{share}比{old}高吗",ask],["read share","parts share"],"rise","contribution")
    yield draw("corrected",[ratio,"分母换成"+alt,ask],["read earlier share","read earlier alt","parts earlier alt"],part="contribution")


if __name__ == "__main__":
    put(ROOT/"design.json",hashes(DESIGN))
    words = ["补缴 应缴单位 在册单位","交卷 入场考生 报名考生","签批 待审事项 登记事项",
             "回访 有效工单 全部工单","返还 到期图书 借出图书","核准 送审项目 全部项目"]
    batches = {"reference":[],"contribution":[]}
    for words_in_domain in words:
        for part,item in domain(words_in_domain):
            batches[part].append(item)
    folder = Path(mkdtemp(prefix="eac-ref-"))
    seal = {"design":fingerprint(ROOT/"design.json")}
    for part,items in batches.items():
        rng.shuffle(items)
        order = [[i,k] for i in range(len(items)) for k in range(3)]
        rng.shuffle(order)
        put(folder/(part+".json"),dict(cases=[x for x,_ in items],order=order))
        put(folder/(part+"-private.json"),[y for _,y in items])
        for name in (part,part+"-private"):
            seal[name]=fingerprint(folder/(name+".json"))
    put(ROOT/"seal.json",seal)
    print(folder)
