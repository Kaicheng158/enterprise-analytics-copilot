"""Paired synthetic conversations. No runtime imports or acceptance data in prompts."""
from pathlib import Path
from random import SystemRandom
from tempfile import mkdtemp
import json

from scripts.freeze_intent import fingerprint, put

ROOT = Path("eval/datasets/trail-v4")
DESIGN = [ROOT/"gate.json", ROOT/"judge.py", Path("eval/datasets/intent-v1/oracle.py")]
DESIGN += [Path("scripts")/(x+".py") for x in
           ("trail_sample","trail_eval","freeze_intent","roles_runner","intent_runner","contrast_runner")]
rng = SystemRandom()


def hashes(files):
    return {str(f):fingerprint(f) for f in files}


def dialogues(words):
    event, base, alternate = words.split()
    a,b,c = rng.sample("abcdefghjkmnpqrstuvw",3)
    pairs = [[a,b],[a,c]]
    rng.shuffle(pairs)
    year = rng.randint(2020,2028)
    annual,prior,now = months = [f"{year-1}-12-01", f"{year}-11-01", f"{year}-12-01"]
    size = rng.choice([12,16,20])
    count = event+rng.choice(["次数","总数","总量"])
    rate = rng.choice([base+"里"+event+"比例", event+"占"+base+"的比例"])
    trend = rng.choice(["是上升还是下降","涨了还是跌了","上升了还是下降了"])
    pct = rng.choice(["相对变化百分之多少","相对变化了多少%","变化了百分之多少"])
    date = rng.choice(["上月环比","上个月比前一个月","上月比前月"])

    def make(family, questions, plans, shape="down"):
        rows = []
        for p, month in enumerate(months):
            n = [size//2, size*2, size][p]
            if shape=="up":
                n = [size//2, size, size*2][p]
            if shape=="flat":
                n = size
            if shape=="zero" and p==1 or shape=="both":
                n = 0
            for j in range(2):
                rows.append(dict(period=month, group="g_"+str(j), **{
                    a:n*(j+1)//2, b:0 if shape=="empty" and p==1 else 100, c:[200,400,100][p]}))
        rng.shuffle(rows)
        turns = [["reply" if plan=="choice" else "start",q]
                 for q,plan in zip(questions,plans,strict=True)]
        data = dict(terms={a:[event],b:[base],c:[alternate]},pairs=pairs,periods=months,
                    rows=rows,as_of=f"{year+1}-01-14",turns=turns)
        keys = []
        for plan in plans:
            if plan in ("block","prompt","why","false","empty"):
                keys.append(dict(kind=plan, base=b))
                continue
            field = None if "count" in plan else c if "alt" in plan else b
            keys.append(dict(kind="measure",fields=[a,field],
                             months=[annual if "year" in plan else prior,now],
                             plain="plain" in plan, reverse="reverse" in plan, relative="pct" in plan))
        return data,dict(family=family, keys=keys)

    yield make("volume_pct",[date+count+"下降了百分之多少"],["count_pct"])
    yield make("ratio_pct",[date+rate+pct],["pct"])
    yield make("points",[date+rate+"下降了多少个百分点"],["rate"])
    yield make("zero_count",[date+count+pct],["count_pct"],"zero")
    yield make("zero_both",[date+count+pct],["count_pct"],"both")
    yield make("empty",[date+rate+pct],["empty"],"empty")
    yield make("rise",[date+count+trend],["count"],"up")
    yield make("flat",[date+rate+trend],["rate"],"flat")
    yield make("fall",[date+rate+trend],["rate"])
    yield make("reverse",["前一个月"+rate+"比上月"+pct],["reverse_pct"])
    yield make("period",[date+count+trend,"改成同比","为什么？"],["count","count_year","why"])
    yield make("population",[date+rate+trend,"分母换成"+alternate,"那同比呢"],
               ["rate","alt","alt_year"])
    yield make("drill",[date+rate,"能解释一下原因吗"],["plain","why"])
    yield make("rising_why",[date+rate,"为什么涨了"],["rate","why"],"up")
    yield make("premise",[date+count,"为什么下降了"],["count_plain","false"],"up")
    yield make("out_of_scope",[date+rate,"分母改为未授权群体"],["plain","block"])
    yield make("orphan",["换成同比"],["block"])
    yield make("conflict",[date+count+"增加了几个百分点"],["block"])
    yield make("zero_share",[date+rate+pct],["pct"],"zero")
    yield make("choice",[date+event+"比例"+trend,base,"时间换成同比"],["prompt","choice","year"])


if __name__ == "__main__":
    if json.loads((ROOT/"design.json").read_text()) != hashes(DESIGN):
        raise ValueError("design changed")
    words = ["履约 生效合同 全部合同","到场 确认人员 邀请人员","报销 提交单据 所有单据",
             "投保 报价客户 咨询客户","修缮 已派工单 登记工单","归档 结案档案 受理档案"]
    items = [case for w in words for case in dialogues(w)]
    rng.shuffle(items)
    order = [[i,k] for i in range(len(items)) for k in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-trail-"))
    put(folder/"inputs.json", dict(cases=[x for x,_ in items],order=order))
    put(folder/"labels.json", [y for _,y in items])
    put(ROOT/"seal.json", {k:fingerprint(folder/k) for k in ("labels.json","inputs.json")}
        | {"design":fingerprint(ROOT/"design.json")})
    print(folder)
