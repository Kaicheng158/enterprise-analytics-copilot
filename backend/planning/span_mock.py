"""Pure offline transport. Input contains clause text and one opaque correlation ID."""
import json
import re
import sys



# Token classes for scope operands. These are lexical categories, not
# accepted sentences. Spans always refer to the normalized user clause.
# Metric aliases valid for the annual tool qualify an adjacent task head.
# Standalone tokens remain part of the source or an uncovered constraint.
FORECAST_OWNER = (r"(?:(?:(?<![a-z0-9_])(?:gmv|sales|revenue)(?![a-z0-9_])|销售额|交易额)"
                  r"\s*的?\s*)?(?:(?<![a-z0-9_])(?:forecast(?:ing)?|prediction|projection)(?![a-z0-9_])|预测)")
VOCAB = {
    "pair": r"\b(?:both|two)\b|两(?:项|个|者)|二者|这俩",
    "global": r"\b(?:all|each|every|everything|globally|throughout)\b|全部|所有|各项|每项|全局|统一|均|都",
    "task": r"\b(?:calculations?|computations?|metrics?|targets?|tasks?|results?|analys[ei]s|questions?|objectives?|measures?|figures?|outputs?|numbers?|items?|parts?)\b|计算|分析|指标|任务|问题|结果|数据|部分|项目|操作|目标|项",
    "forecast": FORECAST_OWNER,
    "orders": r"\b(?:average order (?:value|amount)|order average|aov)\b|平均(?:订单|每单)(?:金额|价值)|客单价",
    "only": r"\b(?:only|just|solely|exclusively|alone|strictly)\b|仅仅|仅|只|唯独",
    "limit": r"\b(?:limit|restrict|confine|limited|restricted|confined)\b|限定|限制|限",
    "area": r"\b(?:region|market|area|country|territory|geography|district)\b|地区|市场|区域|地域|国家|范围|辖区",
    "source": r"\b(?:data|records?|orders?|rows?|sales|transactions?|scope|inputs?|dataset)\b|订单|记录|样本|交易|来源|口径",
    "action": r"\b(?:use|using|take|count|include|consider|keep|apply|base|based|draw|focus|filter|select|run|compute|calculate)\b|使用|取自|核算|采用|考虑|保留|统计|计入|包括|包含|选取|选择|纳入|针对|基于|来自|聚焦|做|看|用|取|算|计",
    "glue": r"\b(?:please|for|from|in|on|of|to|across|within|the|these|those|this|that|must|be|are|is|with|above|same)\b|上述|以上|本次|此次|这次|两个|这|那|前述|该|此|一律|共同|应|请|把|将|按|在|从|为|对|以|中|于|的|内|时",
    "stop": r"\b(?:not|or|either|except|without|exclude|excluding|omit|skip|remove|ignore|unless|never|no|other|but|outside|before|after|since|during|until)\b|不|没|非|除|或|以及|其他|另外|剔除|去掉|但是",
}
WORDS = re.compile("|".join(f"(?P<{k}>{v})" for k,v in VOCAB.items())+
                   r"|(?P<space>[\s,:、'\"“”‘’]+)|(?P<label>[a-z0-9_-]+|.)",re.ASCII)
REST = re.compile(r"(?:[, ]*(?:and )?(?:no other (?:regions?|markets?|areas?|countries|country)|nothing else)"
                  r"|[,、]?\s*(?:其他|其它|其余|别的)(?:地区|市场|区域|地域)(?:不(?:算|计入?|包括在内|计算|统计)|排除|剔除))$")
EDIT = re.compile(r"^(?:instead[ ,]+|change to |改为|改成|更正为|换成)")


def tokens(text):
    edit = EDIT.match(text)
    tail = REST.search(text)
    matches = WORDS.finditer(text,edit.end() if edit else 0,tail.start() if tail else len(text))
    words = [(m.lastgroup,m.start(),m.end()) for m in matches if m.lastgroup!="space"]
    # Positional particles are not disposable inside a name. In particular
    # "中" after an action belongs to the operand, not to the task owner.
    for i,(kind,a,b) in enumerate(words):
        if (kind=="glue" and text[a:b] in ("中","内","的") and i and
                words[i-1][0] in ("action","label") and
                (i+1==len(words) or words[i+1][0] not in ("source","task"))):
            words[i] = ("label",a,b)
    return words, bool(edit), bool(tail)


def extract(text):
    words,edit,tail = tokens(text)
    keys = {k for k,_,_ in words}
    if "stop" in keys or not (keys & {"only","limit"} or tail):
        return None
    roles = keys & {"forecast","orders"}
    if len(roles)>1 or not (roles or keys & {"pair","global"}):
        return None
    unknown = [(a,b) for k,a,b in words if k=="label"]
    if not unknown or any(k!="label" and unknown[0][0]<a<unknown[-1][1] for k,a,b in words):
        return None
    return dict(start=unknown[0][0],end=unknown[-1][1],
                target=next(iter(roles),"all"),polarity="only",replace=edit,complement=tail)


def propose(payload):
    message = json.loads(payload)
    scopes = []
    for i, clause in enumerate(message["instructions"]):
        atom = extract(clause)
        if atom:
            scopes.append(dict(source=i,**atom))
            continue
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
