"""Local blinded deduplication and verification burden for synthetic turns."""
from statistics import median
from scripts.proposal_eval import archive,ROOT,check,hashes,read
from scripts.targets_review import render,save_packet


def visible(run):
    return [(a.get("status"),a.get("question"),[line["text"] for line in a.get("lines",[])])
            for a in run.get("answers",[])]


def review():
    batch = archive()
    data,arms = batch
    check(read(ROOT/"results-seal.json")==hashes([ROOT/"predictions.json",ROOT/"results.json"]))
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
    check(len(key)==108 and not any(m in packet for m in ("baseline","candidate","fixed","mapping")))
    return packet,key


def burden():
    data,arms = archive()
    pred = arms["candidate"]
    chars,refs,repairs = [],[],0
    for pos,(_,repeat) in enumerate(data["order"]):
        if repeat:
            continue
        key,_ = pred["order"][pos]
        answers = pred["pool"][key]["answers"]
        for reply in answers:
            if not reply.get("proposal"):
                continue
            result = reply["proposal"]
            lines = reply["lines"]
            text = "".join(line["text"] for line in lines)
            chars.append(len(text))
            refs.append(len({r for line in lines for r in line["sources"]}))
            x,y = result["candidate"]
            check(f"候选共享 {x}，每组 {y} 分钟" in text)
            check(text.startswith("可以。" if result["plans"] else "不行。"))
            if result["plans"]:
                check(f"共 {len(result['plans'])} 种符合条件" in text)
            if result["blocked"]:
                check("仍无解" in text)
            rendered = [line["text"].split("。")[0] for line in lines if "还差" in line["text"]]
            expected = []
            for point in result["repairs"]:
                x,y = point["add"]
                parts = ([f"共享还差 {x} 分钟"] if x!="0" else [])+([f"每组还差 {y} 分钟"] if y!="0" else [])
                expected.append("、".join(parts))
            check(rendered==expected)
            repairs += len(rendered)
    return dict(answers=len(chars),median_characters=median(chars),median_receipts=median(refs),
                verified_repairs=repairs)


if __name__=="__main__":
    packet,key = review()
    print(len(key),"cases",sum(len(entry["mapping"]) for entry in key),"responses")
    print(burden())
    save_packet(packet,key)
