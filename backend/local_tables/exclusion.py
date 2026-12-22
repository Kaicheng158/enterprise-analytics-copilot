"""Typed negative quantifiers for task-level source restrictions."""
import re

from backend.planning.span_mock import FORECAST_OWNER


ORDERS = re.compile(r"\b(?:aov|order average|average order (?:value|amount))\b|客单价|平均(?:订单|每单)(?:金额|价值)",re.I)
FORECAST = re.compile(FORECAST_OWNER)
EVERY = re.compile(r"\b(?:either|every|both|throughout|globally|all|each|everything)\b|"
                   r"(?:无论|不论|不管)哪(?:一|个)?(?:项|个)|两项|二者|两者|全部|全局|所有|每项|各项|两个|上述|以上")
NEITHER = re.compile(r"\bneither\b")
POSITIVE = re.compile(r"\b(?:include|count|consider|use|contain|take)\b")
NEGATIVE = re.compile(
    r"\b(?:do not (?:use|count|include)|don't (?:use|count|include)|never (?:include|use)|"
    r"leave out|leave|excluded?|excluding|omit|omitted|remove|skip|ignore|without|no)\b|"
    r"不要(?:计入|包含|包括|使用|统计|算)|不(?:包括|包含|计入|统计|考虑|使用|纳入|含|计|算|用)|"
    r"去除|扣除|去掉|排除|剔除|忽略")
SHELL = re.compile(
    r"\b(?:the|of|to|only|for|from|in|on|across|this|that|those|these|please|when|while|computing|"
    r"calculating|calculation[s]?|analysis|analyses|tasks?|metrics?|results?|figures?|outputs?|"
    r"objectives?|items?|measures?|computations?|reports?|steps?|questions?|should|shall|may|must|be|are|is|out)\b|"
    r"对于|针对|请|将|把|均|都|只|仅|在|从|对|里|时|中|的|该|此|这|个|项|两|计算|核算|算|做|分析|结果|任务|指标|部分|问题|步骤|"
    r"报告|数据|一律|需要|必须|[,，:\s]+")
SOURCE = re.compile(r"\b(?:regions?|areas?|markets?|countries|orders?|rows?|records?|data)\b|地区|区域|市场|地域|国家|数据|订单|记录")
PREP = re.compile(r"\s+(?:for|from|in|out of|across|on|when|while)\s+|[,，]|从|用于|针对")
REST = re.compile(r"\b(?:except|without|unless|only|not|and|or|but|before|after)\b|不|除|或|以及|但是|\d{4}")


def owner(text):
    matches = [(key,m) for key,pattern in (("orders",ORDERS),("forecast",FORECAST),("all",EVERY),("pair",NEITHER))
               for m in pattern.finditer(text)]
    if len(matches)!=1:
        return None
    key,m = matches[0]
    if key!="pair" and re.search(r"\bmay\b",text):
        return None
    if not SHELL.sub("",text[:m.start()]+" "+text[m.end():]):
        return key


# This grammar consumes a backward reference only after exactly one
# exclusion. It never resolves a free pronoun from browser history.
REFERENCE = re.compile(
    r"(?:(?:这|那|该|此)(?:一)?(?:条(?!件)|项|个|点)?(?:规定|限制|规则|约束|要求|条件|筛选|操作|范围|口径|设置|做法|指令)?"
    r"|(?:this|that)(?: (?:rule|constraint|instruction|condition|exclusion|restriction|filter))?\b)")
PREDICATE = re.compile(r"\b(?:applies to|holds for)\b|适用于|适用|生效|有效|用于")


def attachment(text):
    subject = REFERENCE.match(text)
    if not subject:
        return text
    rest = text[subject.end():].strip()
    links = list(PREDICATE.finditer(rest))
    if len(links)!=1:
        return text
    link, = links
    return (rest[:link.start()]+" "+rest[link.end():]).strip()


def operands(before,after):
    # The same typed owner can precede the selection, follow the
    # operand or separate a fronted object from its predicate.
    for noun,subject in ((after,before),(before,after)):
        role = owner(subject)
        if role:
            yield role,noun
    if before in ("","please","请"):
        for j in PREP.finditer(after):
            subject = after[j.start():].strip()
            if j[0] in (",","，"):
                subject = attachment(after[j.end():].strip())
            role = owner(subject)
            if role:
                yield role,after[:j.start()].strip()
    if not after:
        for j in re.finditer("从|在",before):
            role = owner(before[j.start():])
            if role:
                yield role,re.sub(r"^请?(?:把|将)","",before[:j.start()]).strip()


def bind(text,groups,complete):
    # Resolve the operator independently of the catalog. A missing area
    # is never evidence for reassigning a constraint to another metric.
    pair = bool(NEITHER.search(text))
    if pair and NEGATIVE.search(text):
        return None
    marks = list((POSITIVE if pair else NEGATIVE).finditer(text))
    if len(marks)!=1:
        return None
    mark, = marks
    before,after = text[:mark.start()].strip(" ,"),text[mark.end():].strip(" ,")
    if mark[0]=="leave":
        if len(re.findall(r"\bout\b",after))!=1:
            return None
        after = re.sub(r"\bout of\b","from",after,count=1)
        after = re.sub(r"\bout\b"," ",after,count=1).strip()
    options = set(operands(before,after))
    if len(options)!=1:
        return None
    role,value = options.pop()
    if not value or REST.search(value) or pair!=(role=="pair"):
        return None
    hits = [g for g in groups if complete(value,g)]
    if len(hits)==1:
        return dict(target=role,group=hits[0],op="exclude")
    if role in ("all","pair") or role=="forecast" and not SOURCE.search(value):
        return None
    return dict(target=role,pending=True,sealed=True)
