"""Local blinded deduplication and verification burden for synthetic turns."""
from statistics import median
from scripts.joint_eval import archive,ROOT,check,hashes,read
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
    from collections import defaultdict
    from fractions import Fraction as F
    data,arms = archive()
    pred = arms["candidate"]
    chars,refs = defaultdict(list),defaultdict(list)
    for pos,(_,repeat) in enumerate(data["order"]):
        if repeat:
            continue
        key,_ = pred["order"][pos]
        for reply in pred["pool"][key]["answers"]:
            if not reply.get("joint"):
                continue
            report = reply["joint"]
            lines,view = reply["lines"],reply["view"]
            text = "".join(line["text"] for line in lines)
            chars[view].append(len(text))
            refs[view].append(len({r for line in lines for r in line["sources"]}))
            rows = report["rows"]
            if report["leaders"]:
                names = "、".join(" + ".join(g) for g in report["leaders"])
                check(lines[0]["text"].startswith(names+" "))
                first = next(r for r in rows if r["groups"]==report["leaders"][0])
                formula = lines[1]["text"].split("取 ")[1].split(" 的")[0]
                for pair,total,used in zip(formula.split(" 与 "),report["tested"],first["usage"],strict=True):
                    check(list(map(F,pair.split("÷")))==[F(total),F(used)])
            else:
                check("无解" in lines[0]["text"])
            if view=="detail":
                for row in rows:
                    name = " + ".join(row["groups"])
                    line, = [l["text"] for l in lines if l["text"].startswith(name+" ") and "峰值" not in l["text"] and "瓶颈" in l["text"]]
                    check(("新增" if not row["before"] else "保留" if row["after"] else "超出") in line)
                    check(("即可翻转" in line)==bool(row["flips"]))
    return {k:dict(answers=len(v),median_characters=median(v),median_receipts=median(refs[k])) for k,v in chars.items()}


if __name__=="__main__":
    packet,key = review()
    print(len(key),"cases",sum(len(entry["mapping"]) for entry in key),"responses")
    print(burden())
    save_packet(packet,key)
