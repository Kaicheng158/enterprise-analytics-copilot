"""Blind the original rules and simulated path, leaving the ablation for machine scoring."""
from scripts.spoken_eval import archive,ROOT,read,hashes,check
from scripts.targets_review import render,save_packet


def review():
    data,arms = archive()
    check(read(ROOT/"results-seal.json")==hashes([ROOT/"predictions.json",ROOT/"results.json"]))
    packet,key = render((data,{m:arms[m] for m in ("baseline","candidate")}))
    check(len(key)==120 and all(sorted(s for group in r["mapping"] for s in group)==["baseline","candidate"]
                                for r in key))
    packet = packet.replace("表内为按月统计的次数。",
                            "作业分钟列以分钟计，其他数值以次数计。请记录确认口径、回查原案是否容易，"
                            "额外输入与核验用时，以及最终决策是否有足够依据。")
    check(not any(m in packet for m in ("baseline","candidate","mapping","<script")))
    return packet,key


if __name__=="__main__":
    packet,key = review()
    print(len(key),"cases",sum(len(r["mapping"]) for r in key),"responses")
    save_packet(packet,key)
