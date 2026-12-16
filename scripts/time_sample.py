"""Draw independent monthly contrasts without importing any application modules."""
from pathlib import Path
from random import SystemRandom
from tempfile import mkdtemp
import json

from scripts.freeze_intent import fingerprint, put

ROOT = Path("eval/datasets/time-v3")
RNG = SystemRandom()
DESIGN = [ROOT/"gate.json", ROOT/"judge.py", Path("eval/datasets/intent-v1/oracle.py")]
DESIGN += [Path("scripts")/(n+".py") for n in
           ("time_sample", "time_eval", "roles_runner", "freeze_intent", "intent_runner", "contrast_runner")]


def domain(words):
    event, base, alternate = words.split()
    a,b,c = RNG.sample(list("abcdefhijkmnoprst"), 3)
    pairs = [[a,b],[a,c]]
    RNG.shuffle(pairs)
    year, month = RNG.randint(2021, 2029), RNG.randint(1, 12)
    stamp = lambda y,m: f"{y:04d}-{m:02d}-01"
    latest = stamp(year, month)
    prior = stamp(year, month-1) if month > 1 else stamp(year-1, 12)
    annual = stamp(year-1, month)
    today = stamp(year, month+1) if month < 12 else stamp(year+1, 1)
    old = RNG.choice(["前一个月", "再前一个月", "前月"])
    new = RNG.choice(["上月", "上个月", "上个完整月"])
    last = RNG.choice(["去年同期", "上年同期"])
    count = event + RNG.choice(["总量", "次数", "总数"])
    rate = RNG.choice([base+"中"+event+"比例", event+"占"+base+"的比例"])
    size = RNG.randint(13, 36)
    step = RNG.randint(2, 10)
    # Use the same cells for each contrast pair. Old and new denominators
    # differ, so a comparison of numerators cannot stand in for the rate.
    def make(kind, question, op="gt", reverse=False, ratio=False, shape=-1,
             yearly=False, first=None, action="start"):
        rows = []
        for p in [annual, prior, latest]:
            factor = 2 if p == latest else 1
            for g in range(2):
                hit = (size+g*8) + (shape*step if p == latest else 0) + (3 if p == annual else 0)
                rows.append(dict(period=p, group="g_"+str(g), **{
                    a:hit*(factor if ratio else 1), b:100*factor, c:200*factor}))
        turns = [["start",question]]
        if first:
            turns = [["start",first],[action,question],["replay",base]]
        data = dict(terms={a:[event], b:[base], c:[alternate]}, pairs=pairs,
                    periods=[annual,prior,latest], as_of=today, rows=rows, turns=turns)
        truth = dict(kind=kind, op=op, reverse=reverse, fields=[a,b if ratio else None],
                     months=[annual if yearly else prior,latest])
        return data,truth

    yield make("earlier", f"{old}{count}比{new}高吗", reverse=True)
    yield make("later", f"{new}{count}比{old}高吗")
    yield make("rise", f"请问{count}，{new}比{old}少吗", "lt", shape=1)
    yield make("same", f"{old}{count}和{new}一样吗", "eq", True, shape=0)
    yield make("tie_false", f"{new}比{old}{count}多了多少", shape=0)
    yield make("bad_premise", f"{new}{count}比{old}高了多少")
    yield make("gap", f"{old}和{new}{count}相差多少", "gap", True, shape=1)
    yield make("points", f"{old}{rate}比{new}高多少个百分点", "gt", True, True)
    yield make("rate_flip", f"{new}{rate}比{old}低吗", "lt", False, True)
    yield make("rate_tie", f"{new}{rate}与{old}持平吗", "eq", False, True, 0)
    yield make("annual", f"{last}{count}比{new}低吗", "lt", True, yearly=True)
    yield make("replace", f"不对，改为{old}{count}比{new}多吗", reverse=True,
               first=f"{new}{event}比例比{old}低吗")
    yield make("population", base, "lt", True, True, 1,
               first=f"{old}{event}比例比{new}低吗", action="reply")
    yield make("time", "上月同比", yearly=True, first=f"上月{count}高吗", action="reply")
    yield make("same_period", f"{new}{count}比上月高吗", "block")
    yield make("three_periods", f"{new}{count}比{old}和{last}低吗", "block")
    yield make("partial", f"本月{count}比{new}高吗", "block")
    yield make("conflict", f"{old}{count}比{new}高还是低，还是同比", "block")
    yield make("direction", f"{new}{event}中{base}比例比{old}低吗", "block")
    yield make("ambiguous", f"{new}和{old}{count}高吗", "block")


def hashes(paths):
    return {str(p):fingerprint(p) for p in paths}


if __name__ == "__main__":
    if json.loads((ROOT/"design.json").read_text()) != hashes(DESIGN):
        raise ValueError("design changed")
    words = ["结清 到期账单 全部账单","录取 报考者 申请者","返工 检验品 量产品",
             "签发 已审单 全部单据","完赛 参赛者 报名者","续费 试用账户 注册账户"]
    entries = [e for line in words for e in domain(line)]
    RNG.shuffle(entries)
    order = [[i,r] for i in range(len(entries)) for r in range(3)]
    RNG.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-time-"))
    put(folder/"inputs.json", dict(cases=[x for x,_ in entries],order=order))
    put(folder/"labels.json", [y for _,y in entries])
    put(ROOT/"seal.json", {n:fingerprint(folder/n) for n in ["inputs.json","labels.json"]}
        | {"design":fingerprint(ROOT/"design.json")})
    print(folder)
