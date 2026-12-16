"""Local blinded review of repeat zero. Do not disclose mappings in the packet."""
from copy import deepcopy

from scripts.decision_eval import ARMS, archive, check
from scripts.roles_review import render_packet, save_packet


def tasks():
    data, predictions = archive()
    for pos,(index,repeat) in enumerate(data["order"]):
        if repeat:
            continue
        case = deepcopy(data["cases"][index])
        scenario = "没有已核准的达标目标"
        if case["target"]:
            side,rate = case["target"]
            threshold = "至少" if side=="higher" else "至多"
            scenario = f"两个完整月的组内目标均为{threshold} {rate}%"
        case["turns"].insert(0,["note",scenario])
        options = {}
        for mode in ARMS:
            pred = predictions[mode]
            key,_ = pred["order"][pos]
            answers = pred["pool"][key].get("answers",[])
            lines = []
            for n,(_,text) in enumerate(case["turns"][1:]):
                lines.append(f"**第 {n+1} 轮　{text}**")
                if n>=len(answers):
                    lines.append("未返回")
                    continue
                answer = answers[n]
                lines.extend([line["text"] for line in answer.get("lines",[])] or
                             [answer.get("question","未返回可读结果")])
            options.setdefault(tuple(lines),[]).append(mode)
        yield index,case,list(options.items())


def render():
    items = list(tasks())
    check(len(items)==72 and len({i for i,_,_ in items})==72)
    return render_packet(items)


if __name__=="__main__":
    packet,key = render()
    print(len(key),"cases",sum(len(entry["mapping"]) for entry in key),"responses")
    save_packet(packet,key)
