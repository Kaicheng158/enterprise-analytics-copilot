"""Local blinded deduplication and verification burden for synthetic turns."""
from statistics import median
from scripts.frontier_eval import archive,ROOT,check,hashes,read
from scripts.targets_review import render,save_packet


def visible(run):
    return [(a.get("status"),a.get("question"),[line["text"] for line in a.get("lines",[])])
            for a in run.get("answers",[])]


def review():
    batch = archive()
    data,arms = batch
    check(read(ROOT/"results-seal.json")==hashes([ROOT/"predictions.json",ROOT/"initial.json",ROOT/"results.json"]))
    for pos,(_,repeat) in enumerate(data["order"]):
        if not repeat:
            def output(name):
                arm = arms[name]
                return visible(arm["pool"][arm["order"][pos][0]])
            check(output("fixed")==output("candidate"))
    packet,key = render(batch)
    for entry in key:
        for arm in entry["mapping"]:
            if "candidate" in arm:
                arm.append("fixed")
    packet = packet.replace("表内为按月统计的次数。",
                            "按月统计，作业分钟列以分钟计，其他数值列以次数计。"
                            "请另记核验用时、需要回查的数值及难以确认的假设。")
    check(len(key)==96 and not any(m in packet for m in ("baseline","candidate","fixed","mapping")))
    return packet,key


def burden():
    data,arms = archive()
    pred = arms["candidate"]
    chars,refs,counts = [],[],[]
    for pos,(_,repeat) in enumerate(data["order"]):
        if repeat:
            continue
        key,_ = pred["order"][pos]
        answers = pred["pool"][key]["answers"]
        prior = None
        for reply in answers:
            if reply.get("allocation"):
                prior = reply["allocation"]
            if not reply.get("frontier"):
                continue
            lines = reply["lines"]
            text = "".join(line["text"] for line in lines)
            chars.append(len(text))
            refs.append(len({r for line in lines for r in line["sources"]}))
            displayed = [s["text"] for s in lines if "共享 +" in s["text"]]
            expected = []
            for origin,branch in reply["frontier"]["branches"].items():
                rates = prior["variants"][origin]["minutes"]
                for case in branch.get("cases",[]):
                    for point in case["points"]:
                        x,y = point["add"]
                        groups = [" + ".join(f"{g} {prior['need'][g]}×{rates[g]}" for g in plan)
                                  for plan in point["plans"]]
                        prefix = "符合偏好，" if case["preferred"]==point["add"] else ""
                        expected.append(prefix+f"共享 +{x}，每组 +{y} 分钟。"+" 或 ".join(groups)+"。")
            check(displayed==expected)
            counts.append(len(displayed))
    return dict(answers=len(chars),median_characters=median(chars),median_receipts=median(refs),
                median_points=median(counts),verified_points=sum(counts))


if __name__=="__main__":
    packet,key = review()
    print(len(key),"cases",sum(len(entry["mapping"]) for entry in key),"responses")
    print(burden())
    save_packet(packet,key)
