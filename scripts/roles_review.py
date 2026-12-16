"""Make a local, unscored human review packet from frozen synthetic outputs."""
from pathlib import Path
from random import SystemRandom
from tempfile import mkdtemp

from scripts.roles_eval import ROOT, check, fingerprint, put, read, validate

DIMENSIONS = ("决策相关性", "可执行性", "表达清晰度", "核验便利性")
GUIDE = (
    "请独立阅读每份回答并对四项分别给 0、1 或 2 分，无法判断请写 NA。"
    "0 表示没有帮助或存在误导，1 表示部分有用，2 表示足以支持本次核查。"
    "请判断发现是否对应业务问题、能否指出下一步、能否读懂变化、能否从表格核实。"
    "若有两份回答，请分别打分，再写明优先采用哪份、同等或均不采用，并说明原因。"
    "如发现口径、数值或证据错误，请单独标出，不用偏好分抵消。"
)


def items():
    data = validate(ROOT)
    # Use the preregistered strata, never scores or the observed winner.
    strata = read(ROOT/"results.json")["segment"]
    runs = [read(ROOT/(name+".json")) for name in ("segment", "composition")]
    for pos, (index, repeat) in enumerate(data["order"]):
        if repeat != 0:
            continue
        case = data["cases"][index]
        if strata[pos]["family"] not in {"open", "priority_mix", "priority_group"}:
            continue
        check(len(case['turns']) == 1)
        responses = {}
        for name, run in zip(("segment", "composition"), runs):
            answer = run[pos]["turns"][0]["answer"]
            lines = tuple(line["text"] for line in answer["lines"])
            responses.setdefault(lines, []).append(name)
        yield index, case, list(responses.items())


def render():
    tasks = list(items())
    check(len(tasks) == 18 and sorted(len(x[2]) for x in tasks) == [1]*12 + [2]*6)
    return render_packet(tasks)


def render_packet(tasks):
    rng = SystemRandom()
    rng.shuffle(tasks)
    key = []
    packet = ["# 业务调查独立评审", GUIDE, "均为合成数据。表内为按月统计的次数。"]
    for n, (index, case, options) in enumerate(tasks, 1):
        rng.shuffle(options)
        key.append(dict(number=n, index=index, mapping=[arms for _, arms in options]))
        questions = [text for action, text in case["turns"] if action != "replay"]
        packet += [f"## 问题 {n}", *questions, "业务日 " + case["as_of"]]
        fields = list(case["terms"])
        rng.shuffle(fields)
        table = ["|月份|分组|" + "|".join(case["terms"][k][0] for k in fields) + "|",
                 "|" + "---|"*(2+len(fields))]
        for r in sorted(case["rows"], key=lambda row: (row["period"], row["group"])):
            table.append(f"|{r['period'][:7]}|{r['group']}|" +
                         "|".join(str(r[k]) for k in fields) + "|")
        packet.append("\n".join(table))
        for label, (lines, _) in zip("AB", options):
            packet += ["### 回答 " + label, *lines,
                       "　".join(dim+" ___" for dim in DIMENSIONS), "依据及事实疑点 ___"]
        if len(options) == 2:
            packet.append("优先选择及原因 ___")
    return "\n\n".join(packet)+"\n", key


def save_packet(packet, key):
    folder = Path(mkdtemp(prefix="eac-roles-review-"))
    path = folder/"review.md"
    with path.open("x", encoding="utf-8") as out:
        out.write(packet)
    # The mapping stays outside the recipient directory.
    private = Path(mkdtemp(prefix="eac-roles-map-"))/"map.json"
    put(private, dict(packet=fingerprint(path), key=key))
    print(path)
    print(private)


if __name__ == "__main__":
    save_packet(*render())
