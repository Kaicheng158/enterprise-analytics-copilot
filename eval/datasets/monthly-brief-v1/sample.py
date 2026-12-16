"""Build isolated, reproducible synthetic rows. No product imports."""
from hashlib import sha256
from io import BytesIO
from random import Random
from zipfile import ZipFile, ZipInfo
from tests.dataset_fixtures import workbook

QUESTIONS = (
    ("最近完整月销售额环比怎么样？","请帮我看看最新完整月的销售额环比","销售额最近两个月变化了多少？"),
    ("最新月份销售收入比前一个月增长多少？","销售额环比","请比较最后两个完整月的销售额"),
    ("这两年的销售有什么经营异常？","帮我看看全部月份销售额的变化","这份数据的销售额趋势怎么样？"),
    ("最近完整月销售额环比","最新完整月销售额环比","比较最近两个月销售额"),
    ("只分析毛利率，不看销售额","最新月利润率环比","销售额和成本环比"),
    ("去掉西区后的销售额环比","销售额同比变化","最近完整月销售额环比，按订单均价算"),
)
FAULTS = ("concurrent","changed","revision","foreign","inflight","revoked","exit","tamper")


def sample(seed,kind,index):
    rng = Random(f"{seed}-{kind}-{index}")
    first = rng.randint(2020,2023)
    data = []
    for i in range(24):
        if kind==3 and i==22:
            continue
        for group in ("East","West"):
            cents = rng.randint(21000,81000)
            if kind==0 and i==23:
                cents //= 9
            if kind==2 and i==9:
                cents *= 20
            if i>=22 and kind in (1,2):
                cents = 49025 + 200*index + (i-22)*(index-1)*123
            data.append([group,f"{cents//100}.{cents%100:02}",f"{first+i//12}-{i%12+1:02}-01"])
    rng.shuffle(data)
    return [["region","revenue","date"],*data]


def encode(rows,fmt):
    if fmt=="csv":
        return ("\n".join(",".join(r) for r in rows)+"\n").encode()
    out = BytesIO()
    with ZipFile(BytesIO(workbook(rows))) as source,ZipFile(out,"w") as target:
        for name in source.namelist():
            target.writestr(ZipInfo(name),source.read(name))
    return out.getvalue()


def manifest(seed):
    return {f"{fmt}-{k}-{i}":sha256(encode(sample(seed,k,i),fmt)).hexdigest()
            for fmt in ("csv","xlsx") for k in range(6) for i in range(3)}
