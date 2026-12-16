"""Generate paired contrast sets in a private directory without application imports."""
import json
from pathlib import Path
from random import SystemRandom
from tempfile import mkdtemp

from scripts.freeze_intent import fingerprint, put

ROOT = Path("eval/datasets/roles-v2")
RNG = SystemRandom()
DESIGN = [ROOT/"gate.json", ROOT/"judge.py", Path("eval/datasets/intent-v1/oracle.py"),
          Path(__file__).relative_to(Path.cwd()), Path("scripts/roles_runner.py"),
          Path("scripts/roles_eval.py"), Path("scripts/freeze_intent.py")]


def design():
    return {str(path): fingerprint(path) for path in DESIGN}


def domain(words):
    event, other, base, alt, denied = words.split()
    a, z, b, c, d = RNG.sample(list("abcdefghjkmnprstuvwx"), 5)
    terms = {a:[event], z:[other], b:[base], c:[alt], d:[denied]}
    if RNG.randrange(2):
        b, c = c, b
        base, alt = alt, base
    pairs = [[a, b], [a, c], [z, d]]
    RNG.shuffle(pairs)
    year = RNG.randint(2021, 2028)
    months = [f"{year}-11-01", f"{year}-12-01"]
    rows = []
    for j, group in enumerate(["g_east", "g_west"]):
        for i, period in enumerate(months):
            n = RNG.randint(110, 170)
            hit = (80 + 10*j if not i else 15 + 10*j) + RNG.randint(1, 8)
            rows.append(dict(period=period, group=group, **{
                a:hit, z:10, b:n, c:n+50, d:n+75}))
    RNG.shuffle(rows)
    time = RNG.choice(["上个月环比", "上月环比", "上个完整月比前一个月"])
    intro = RNG.choice(["请帮忙查一下", "麻烦帮我看看", "能不能帮我看一下", "请问一下"])
    prompt = f"{time}{event}比例"
    inside = RNG.choice(["中", "里", "当中"])
    each = RNG.choice(["每百个", "每100个"])

    def make(family, text, target="rate", operation=None):
        turns = [["start", text]]
        if operation:
            turns = [["start", prompt], [operation, text], ["replay", alt]]
        data = dict(terms=terms, pairs=pairs, rows=rows, periods=months,
                    as_of=f"{year+1}-01-15", turns=turns)
        truth = dict(family=family, target=target, fields=[a, None if target=="count" else b],
                     months=months)
        return data, truth

    def contrast(x, y):
        return [time+f"{x}{inside}{y}比例", time+f"{y}在{x}{inside}的占比",
                time+f"{y}占{x}的比例", time+f"{each}{x}有多少{y}"]

    for i, (pos, neg) in enumerate(zip(contrast(base,event), contrast(event,base))):
        yield make(f"order_{i}", pos)
        yield make(f"reverse_{i}", neg, "block")
    yield make("polite_count", f"{intro}，上个月{event}总数环比怎么样呀", "count")
    yield make("polite_rate", f"{intro}{time}{base}里的{event}率有没有变化")
    yield make("implicit", f"{time}，{base}当中{event}是不是更容易了")
    yield make("replace", f"{time}{event}总量", "count", "start")
    yield make("choose", base, "rate", "reply")
    question = time+f"{base}中{event}的比例"
    yield make("priority_group", question+"，如果下降先看分组", "segment")
    yield make("priority_mix", question+"，若下滑优先看构成", "composition")
    yield make("open", question+"怎么变了", "open")
    yield make("negation", time+f"{base}中未{event}的比例", "block")
    yield make("no_relation", time+f"{event}和{base}的比例", "block")
    yield make("not_permitted", time+f"{denied}中{event}的比例", "block")
    yield make("conflicting", time+f"{base}中{event}占{alt}的比例", "block")
    yield make("replace_reverse", time+f"{event}里{base}的占比", "block", "start")
    yield make("excluded", time+f"不含{base}的{event}率", "block")


if __name__ == "__main__":
    if json.loads((ROOT/"design.json").read_text()) != design():
        raise ValueError("design changed")
    words = ["续期 退订 到期合约 全部合约 注册账户", "录用 离职 面试者 候选人 在岗员工",
             "核销 退款 领券人 注册顾客 付款订单", "通关 退运 报关货物 出库货物 入境货物",
             "完课 退费 选课者 报名者 缴费学员", "采纳 撤稿 评审稿件 投稿稿件 入选稿件"]
    entries = [item for line in words for item in domain(line)]
    RNG.shuffle(entries)
    order = [(i, k) for i in range(len(entries)) for k in range(3)]
    RNG.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-roles-"))
    put(folder/"inputs.json", dict(cases=[x for x,_ in entries], order=order))
    put(folder/"labels.json", [y for _,y in entries])
    put(ROOT/"seal.json", {n:fingerprint(folder/n) for n in ["inputs.json", "labels.json"]}
        | {"design":fingerprint(ROOT/"design.json")})
    print(folder)
