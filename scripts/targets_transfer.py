"""Pre-registered challenge set for two independent semantic failures."""
from pathlib import Path
from tempfile import mkdtemp

from scripts.targets_sample import ROOT, draw, fingerprint, put, rng

EXTRA = ROOT/"transfer"
DOMAINS = ("认证 申请 higher","中断 启动 lower","履约 签约 higher","破损 入库 lower")
PROMPTS = {
    "compound": ("请看看达标难度和目标缺口","目标距离以及达标可行性呢","同时看目标差距与达标难度"),
    "mixed": ("净收益和达标次数呢","需要几次，能保证收益吗"),
    "forbidden": ("不要南区，按百分点算","只统计一组的次数","不含最小组，再查百分点"),
    "far": ("达标缺口最大的是谁","谁离门槛最远"),
    "ease": ("哪组达标最轻松","谁达标最简单"),
    "exclude": ("不用次数，按百分点算","只按百分点，不看次数"),
    "events": ("换成次数呢","请按次数算一下"),
    "pp": ("那百分点呢","按百分点看看"),
    "ambiguous": ("换算成百分比呢","差了百分之多少"),
    "value": ("净收益如何","哪组回报最高"),
}
FAMILIES = ("compound","denied_filter","focus","ease","units","expiry","revoke","only_money")


def sample(domain,family):
    case,key = draw(domain,family)
    if family=="focus":
        key["meanings"][1] = "exclude"
    for turn,name in zip(case["turns"][1:],key["meanings"],strict=True):
        turn[1] = rng.choice(PROMPTS[name])
    return case,key


if __name__=="__main__":
    batch = [sample(d,f) for d in DOMAINS for f in FAMILIES]
    rng.shuffle(batch)
    cases,keys = zip(*batch)
    order = [(i,r) for i in range(len(cases)) for r in range(3)]
    rng.shuffle(order)
    folder = Path(mkdtemp(prefix="eac-sem07-extra-"))
    put(folder/"input.json",dict(cases=cases,order=order))
    put(folder/"key.json",keys)
    paths = [Path("scripts/targets_transfer.py"),ROOT/"gate.json",ROOT/"judge.py",
             Path("docs/targets-v7-transfer.md")]
    put(EXTRA/"gate.json",dict(files={str(p):fingerprint(p) for p in paths},
                               inputs=fingerprint(folder/"input.json"),key=fingerprint(folder/"key.json")))
    print(folder)
