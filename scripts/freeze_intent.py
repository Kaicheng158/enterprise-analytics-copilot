"""Create two separate synthetic partitions. No production imports."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from random import SystemRandom
from tempfile import mkdtemp

ROOT = Path("eval/datasets/intent-v1")
rng = SystemRandom()


def put(path, value):
    with path.open("x") as stream:
        json.dump(value, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def month(anchor, back):
    y,m = divmod(anchor.year*12+anchor.month-1-back,12)
    return date(y,m+1,1).isoformat()


def case(domain, kind):
    subject, active, alt, population, other = domain.split()
    a,z,b,c = rng.sample(["v_"+chr(i) for i in range(97,123)],4)
    ambiguous = kind == "two_bases"
    second = rng.choice([True,False])
    ratio = kind not in ("implicit_count","stable","two_goals","unclear_measure")
    base = c if second else b
    word = other if second else population
    lexicon = {a:[subject,active], z:[alt], b:[population], c:[other]}
    anchor = date(rng.randint(2023,2026),rng.randint(1,12),rng.randint(2,24))
    months = [month(anchor,i) for i in range(14,-1,-1)]
    start, end = month(anchor,13 if kind=="yoy" else 2), month(anchor,1)
    time = rng.choice(["上月环比","上个完整月比再前一个月","上个月跟前一个月比"])
    if kind == "yoy":
        time = rng.choice(["上月同比","上个月比去年同期"])
    if kind == "partial":
        time = "本月至今环比"
    if kind == "unclear_time":
        time = rng.choice(["最近","上个月","这段时间"])
    question = rng.choice([f"{word}里，{active}是不是更容易了", f"每百个{word}中有多少{subject}",
                           f"{word}当中{active}的机会变小了吗",f"{subject}在{word}里的占比有变化吗"])
    if kind == "implicit_count":
        question = rng.choice([f"一共发生了多少{subject}", f"{active}的次数少了吗",
                               f"总共{active}了几次"])
    if kind == "two_bases":
        question = f"{active}的比例有没有下滑"
    if kind == "two_goals":
        question = f"{subject}和{alt}的次数怎么变了"
    if kind == "unclear_measure":
        question = f"{active}的表现怎么样"
    if kind == "stable":
        question = f"{subject}总量有变化吗"
    if kind == "negated":
        question = f"别看{subject}次数，改看{alt}的比例"
    if kind == "gap":
        months.remove(start)
    errors = {"two_bases":"population","two_goals":"goal","unclear_measure":"definition",
              "unclear_time":"time","partial":"incomplete","gap":"missing_period",
              "zero":"zero_base","negated":"goal"}
    truth = dict(kind=kind,fields=[a,base if ratio else None],months=[start,end],
                 clarify=errors.get(kind))
    rows = []
    for p in months:
        for j,g in enumerate(("g_a","g_b")):
            rate = rng.randint(9,25) if not j else rng.randint(48,70)
            n = rng.randint(1,4)
            if p in (start,end):
                final = p == end
                rate = 20+40*j
                n = 2
                if kind == "mix_reversal":
                    n = 9 if j == int(not final) else 1
                    rate += 4*final
                elif kind == "open_decline":
                    n = 1+j if final else 2
                    rate -= (10+12*j)*final
                elif kind == "stable":
                    pass
                elif final:
                    rate += 7 if ratio else -5
                if kind == "zero" and final:
                    n = 0
            values = {a:n*rate, z:n*rng.randint(1,50), b:n*100, c:n*200}
            rows.append(dict(period=p,group=g,**values))
    rng.shuffle(rows)
    pairs = [[a,b],[a,c]] if ambiguous or rng.choice([True,False]) else [[a,base]]
    keys = list(lexicon)
    rng.shuffle(keys)
    return dict(question=time+"，"+question+"？", as_of=anchor.isoformat(), periods=months,
                units={k:"count" for k in keys}, pairs=pairs+[[z,b]], terms=lexicon, rows=rows), truth


def main():
    for line in (ROOT/"criteria.sha256").read_text().splitlines():
        expected, filename = line.split()
        if fingerprint(ROOT/filename) != expected:
            raise ValueError("criteria_changed")
    gate = json.loads((ROOT/"gate.json").read_text())
    domains = ["签约 签下 解约 有效线索 全部线索","获批 批下来 撤回 合格申请 所有申请",
               "结业 学完 退课 开课学员 注册学员","签收 送到 退回 发运包裹 下单包裹",
               "复购 再买 流失 活跃会员 全部会员","达标 过关 复检 送检批次 生产批次"]
    items = [case(d,k) for d in domains for k in gate["scenarios"]]
    rng.shuffle(items)
    order = [(i,a,r) for i in range(len(items)) for a in gate["arms"] for r in range(3)]
    rng.shuffle(order)
    directory = Path(mkdtemp(prefix="eac-intent-",dir="/private/tmp"))
    put(directory/"stimuli.json", dict(cases=[x[0] for x in items],order=order))
    put(directory/"private.json", [x[1] for x in items])
    put(ROOT/"seal.json",dict(input=fingerprint(directory/"stimuli.json"),
                              private=fingerprint(directory/"private.json"),
                              generator=fingerprint(Path(__file__)),
                              criteria=fingerprint(ROOT/"criteria.sha256")))
    print(directory)


if __name__ == "__main__":
    main()
