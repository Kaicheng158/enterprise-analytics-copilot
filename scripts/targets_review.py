"""Local blinded review of repeat zero. Do not disclose mappings in the packet."""
from copy import deepcopy

from scripts.targets_eval import ARMS, archive, check
from scripts.roles_review import render_packet, save_packet


def tasks(batch=None):
    data, predictions = batch or archive()
    for pos,(index,repeat) in enumerate(data["order"]):
        if repeat:
            continue
        case = deepcopy(data["cases"][index])
        scenario = "没有已核准的达标目标"
        if case["target"]:
            side,rate = case["target"]
            threshold = "至少" if side=="higher" else "至多"
            scenario = f"两个完整月的组内目标均为{threshold} {rate}%"
        for turn in case["turns"]:
            if turn[0] in ("expiry","revoke"):
                note = "会话已过期" if turn[0]=="expiry" else "已撤回授权"
                turn[1] = f"（{note}）"+turn[1]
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
                             [answer.get("question","已终止" if answer.get("status")=="abort" else "未提供结果")])
            options.setdefault(tuple(lines),[]).append(mode)
        yield index,case,list(options.items())


def render(batch=None):
    size = len(batch[0]["cases"]) if batch else 96
    items = list(tasks(batch))
    check(len(items)==size and len({i for i,_,_ in items})==size)
    return render_packet(items)


if __name__=="__main__":
    import sys
    if sys.argv[1:]==["next"]:
        from scripts.targets_next import sealed
        for path,_,data,pred in sealed():
            packet,key = render((data,pred))
            print(path.name,len(key),"cases",sum(len(entry["mapping"]) for entry in key),"responses")
            save_packet(packet,key)
    else:
        save_packet(*render())
