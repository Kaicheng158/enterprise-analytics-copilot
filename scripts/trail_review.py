"""Deduplicated public answers, no private labels or suggested scores."""
from scripts.roles_review import render_packet, save_packet
from scripts.trail_next import ROOT, check, read, validate


def render():
    data = validate(ROOT)
    runs = {arm:read(ROOT/(arm+".json")) for arm in ("segment","composition")}
    tasks = []
    for pos,(i,k) in enumerate(data["order"]):
        if k:
            continue
        case = data["cases"][i]
        answers = {}
        for arm,records in runs.items():
            lines = []
            for number, turn in enumerate(records[pos]["turns"],1):
                report = turn["answer"]
                lines.append(f"**第 {number} 轮**")
                if report["status"]=="verified":
                    lines.extend(line["text"] for line in report["lines"])
                else:
                    check(report["status"]=="clarify")
                    lines.append(report["question"])
                    if report.get("options"):
                        lines.append(" / ".join(report["options"]))
            answers.setdefault(tuple(lines),[]).append(arm)
        prompts = [[op,f"第 {n} 轮　{q}"] for n,(op,q) in enumerate(case["turns"],1)]
        tasks.append((i,dict(case,turns=prompts),list(answers.items())))
    check(len(tasks)==120)
    return render_packet(tasks)


if __name__ == "__main__":
    save_packet(*render())
