"""Local blinded deduplication and verification burden for synthetic turns."""
from statistics import median
from scripts.sensitivity_eval import archive,ROOT,check,hashes,read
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
    from fractions import Fraction as F
    import re
    data,arms = archive()
    pred = arms["candidate"]
    chars,refs,checks = [],[],0
    for pos,(_,repeat) in enumerate(data["order"]):
        if repeat:
            continue
        key,_ = pred["order"][pos]
        for reply in pred["pool"][key]["answers"]:
            if not reply.get("sensitivity"):
                continue
            result = reply["sensitivity"]
            lines = reply["lines"]
            text = "".join(line["text"] for line in lines)
            chars.append(len(text))
            refs.append(len({r for line in lines for r in line["sources"]}))
            rows = result["rows"]
            old = sum(r["before"] for r in rows)
            kept = sum(r["before"] and r["after"] for r in rows)
            check(f"原 {old} 种组合中 {kept} 种仍达标，新增 {len(rows)-old} 种" in text)
            for row in rows:
                prefix = " + ".join(row["groups"])+"，"
                line, = [l["text"] for l in lines if l["text"].startswith(prefix)]
                check(("新增" if not row["before"] else "仍可" if row["after"] else "超出") in line)
                match = re.search(r"精确值 \(([-0-9/]+)\)%|临界 ([-0-9.]+)%",line)
                check(match and F(match[1] or match[2])==F(row["threshold"]))
                expected = "、".join("共享上限" if k=="pool_minutes" else "每组上限" for k in row["bottleneck"])
                check(line.endswith("瓶颈为"+expected+"。"))
                checks += 1
    return dict(answers=len(chars),median_characters=median(chars),median_receipts=median(refs),
                thresholds_verified=checks)


if __name__=="__main__":
    packet,key = review()
    print(len(key),"cases",sum(len(entry["mapping"]) for entry in key),"responses")
    print(burden())
    save_packet(packet,key)
