"""Independent conversation review, with one observation per unique case."""
from collections import Counter
from scripts.reference_eval import ROOT, STAGES, validate, read, check
from scripts.roles_review import render_packet, save_packet


def display(turns):
    for n,turn in enumerate(turns,1):
        answer=turn["answer"]
        yield f"**第 {n} 轮**"
        if answer["status"]=="verified":
            yield from (line["text"] for line in answer["lines"])
        else:
            check(answer["status"]=="clarify")
            yield answer["question"]
            if answer.get("options"):
                yield " / ".join(answer["options"])


def render(part):
    data=validate(ROOT,part)
    arms = {"old":read(ROOT/"old"/(part+"-segment.json")),
            "segment":read(ROOT/part/(part+"-segment.json"))}
    tasks=[]
    for pos,(index,k) in enumerate(data["order"]):
        if k:
            continue
        case=data["cases"][index]
        answers={}
        for arm,runs in arms.items():
            lines=tuple(display(runs[pos]["turns"]))
            answers.setdefault(lines,[]).append(arm)
        prompts=[[op,f"第 {n} 轮　{question}"] for n,(op,question) in enumerate(case["turns"],1)]
        tasks.append((index,dict(case,turns=prompts),list(answers.items())))
    check(len(tasks)==STAGES[part])
    return render_packet(tasks)


def indicators():
    data=validate(ROOT,"reference")
    scores=read(ROOT/"reference/results.json")
    for arm in ("old","segment","composition"):
        path=ROOT/arm/"reference-segment.json" if arm=="old" else ROOT/"reference"/("reference-"+arm+".json")
        counts=Counter()
        for (_,repeat),result,rows in zip(data["order"],read(path),scores[arm],strict=True):
            if repeat:
                continue
            for turn,row in zip(result["turns"],rows,strict=True):
                if row["action"]!="why":
                    continue
                counts["valid_why"]+=1
                answer=turn["answer"]
                if answer.get("explanation",{}).get("kind")=="false_premise":
                    counts["false_denial"]+=1
                if row["error"] is None:
                    counts["grounded"]+=1
        print(arm,dict(counts))
    data=validate(ROOT,"contribution")
    out=read(ROOT/"contribution/contribution-segment.json")
    comparisons=[]
    for (_,repeat),result in zip(data["order"],out,strict=True):
        if repeat:
            continue
        first,next_turn=[x["answer"] for x in result["turns"][:2]]
        finding=first.get("finding") or {}
        if (finding.get("kind")=="segment" and first["measure"]["unit"]=="share"
                and "contribution" in next_turn):
            comparisons.append(finding["group"] not in next_turn["contribution"]["leaders"])
    print("distinct within-rate and contribution leaders",sum(comparisons),len(comparisons))


if __name__=="__main__":
    indicators()
    for part in STAGES:
        packet,key=render(part)
        print(part,len(key),sum(len(x["mapping"]) for x in key))
        save_packet(packet,key)
