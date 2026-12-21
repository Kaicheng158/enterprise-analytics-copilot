"""Pure offline transport. Input contains clause text and one opaque correlation ID."""
import json
import re
import sys


def propose(payload):
    message = json.loads(payload)
    scopes = []
    for i, clause in enumerate(message["instructions"]):
        verb = re.search(r"(?<![a-z0-9_])(?:use|take|count|consider|include|keep)\s+|"
                         r"[只仅](?:纳入|统计|核算|看|计|算)\s*", clause)
        if not verb:
            raise ValueError("abstain")
        tail = clause[verb.end():]
        stop = re.search(r"\s+(?:alone|exclusively|and (?:no other|nothing else))\b|[,、]",tail)
        end = verb.end() + (stop.start() if stop else len(tail))
        context = clause[:verb.start()]+" "+clause[end:]
        if re.search("forecast|prediction|projection|预测",context):
            target = "forecast"
        elif re.search("order|客单|每单|订单",context):
            target = "orders"
        else:
            target = "all"
        scopes.append(dict(source=i,start=verb.end(),end=len(clause[:end].rstrip()),target=target,
                           polarity="only", complement=bool(re.search(
                               r"no other|nothing else|其他|其它|其余|别的",context)),
                           replace=clause.startswith(("改成","改为","换成","更正为","instead","change to"))))
    goals = []
    for i,text in enumerate(message["objectives"]):
        forecast = bool(re.search("forecast|predict|project|预测",text))
        role = "forecast" if forecast else "orders"
        goals.append(dict(source=i,metric="gmv_forecast" if forecast else "average_order_value",
                          depends_on=[s["source"] for s in scopes if s["target"] in ("all",role)]))
    return json.dumps(dict(version="scope-spans-v2",request=message["request"],goals=goals,scopes=scopes))


if __name__=="__main__":
    try:
        print(propose(sys.stdin.buffer.read(16385)))
    except (KeyError,ValueError):
        sys.exit(2)
