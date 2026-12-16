"""Blind the repeat-zero synthetic inverse conversations for independent review."""
from scripts.inverse_eval import archive,ROOT,check,hashes,read
from scripts.targets_review import render,save_packet


def review():
    batch = archive()
    check(read(ROOT/"results-seal.json")==hashes([ROOT/"predictions.json",ROOT/"results.json"]))
    packet,key = render(batch)
    packet = packet.replace("表内为按月统计的次数。",
                            "表内按月统计，作业分钟列以分钟计，其他数值列以次数计。"
                            "请另记核验用时、需要回查的数值及难以确认的假设。")
    check(len(key)==84 and not any(m in packet for m in ("baseline","candidate","mapping")))
    return packet,key


def burden():
    from statistics import median
    (data,arms) = archive()
    pred = arms["candidate"]
    chars,refs,proofs,blocks = [],[],0,0
    for pos,(_,repeat) in enumerate(data["order"]):
        if repeat:
            continue
        key,_ = pred["order"][pos]
        for reply in pred["pool"][key].get("answers",[]):
            if not reply.get("inverse"):
                continue
            lines = reply["lines"]
            text = "".join(line["text"] for line in lines)
            chars.append(len(text))
            refs.append(len({r for line in lines for r in line["sources"]}))
            proofs += int("最低用量" in text and "×" in text)
            blocks += int("仍无解" in text)
    return dict(answers=len(chars),median_characters=median(chars) if chars else None,
                median_receipts=median(refs) if refs else None,proofs=proofs,blocked=blocks)


if __name__=="__main__":
    packet,key = review()
    print(len(key),"cases",sum(len(entry["mapping"]) for entry in key),"responses")
    print(burden())
    save_packet(packet,key)
