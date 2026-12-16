"""Bind resource, target, and retention independently; reject unbound qualifiers."""
from dataclasses import replace
import re

from ..core import need
from ..resources.language import number
from .solver import Goal


WORDS = {
    "pool": "共享 总共 合计 总量 总工时 总时间 总次数 整体 总预算",
    "group": "每组 单组 各组 每个组 逐组",
    "time": "分钟 工时 时间 小时",
    "count": "次数 次 单 件 名额",
    "keep": "保持原分配 保持既有分配 维持原分配 分配不变 原分配不变 保留 不允许重排 不能重排 不改变 不动 维持 锁定 不重排 不重新分配",
    "reset": "重排 重新分配 重新安排 重分配 调整分配",
    "compare": "比较 对比 分别",
    "more": "再多 多 再增加 额外",
    "all": "所有组 全部组 全部 全部未达标组",
    "absolute": "达到 总计达到 至少有 新增 目标为 目标是",
    "increase": "增加 加 补 追加 增 长 提高 增加到 扩充 补充 增加量",
    "ask": "最少 至少 还差 需要 还需 最低 最小 多少 几 还要",
    "explain": "为什么 为啥 原因 瓶颈 卡在哪 哪个限制",
    "commit": "已投入 实际分配 已用 已花 实际投入",
    "whole": "整分钟 整数分钟 按整分钟",
    "other": """我 想 知道 请 请问 那 如果 按 算 看 再 还 要 才 才能 可以 能 能够 让
               允许 下 原来 原 既有 当前 现有 分配 方案 条件 不变 保持 资源 上限 限额 只 仅
               的 是 为 呢 吗 呀 啊 吧 了 一下 组 达标 够 不够 够用 不行 仍 无解 也 和 与
               是否 有 得 到 同时 另外 都 一共 现在 到底 目前""",
}
LEXICON = {word:k for k,words in WORDS.items() for word in words.split()}
NUMBER = r"[0-9]{1,3}|[一二三四五六七八九十两]+"
TOKEN = re.compile(rf"(?P<option>方案(?:{NUMBER}))|(?P<goal>(?:{NUMBER})个?组)|"+
                   "|".join(map(re.escape,sorted(LEXICON,key=len,reverse=True)))+r"|.")
SIGNAL = re.compile("再多|多达标|至少|还差|最少|最低|最小|增加多少|多少分钟|加几|追加|分配不变|保持原分配|保持既有分配|维持原分配|保留|重排|瓶颈|还需")


def parse(text,last=None,*,remaining=None):
    if last and text in ("为什么","为什么呢","瓶颈在哪","怎么核算","为什么不行"):
        return last
    # A numeric change to a limit is a new forward request.
    if re.search(r"(?:改成|调整为|改为|换成|上限|最多|共享|每组|共)[0-9]+(?:分钟|小时|次)",text) and not SIGNAL.search(text):
        return None
    if not SIGNAL.search(text) and not (last and re.search("每组|共享|重新分配|方案|原因|为什么",text)):
        return None
    if not last and not re.search("分钟|工时|时间|次数|几次|多少次|再多|多达标|多一组",text):
        return None
    if re.search("每次|每单|环比|同比|每小时",text) and not re.search("再多|多达标",text):
        return None
    roles,counts,options = set(),[],[]
    for match in TOKEN.finditer(text):
        word = match[0]
        if word in ",。;!?、":
            continue
        if match.lastgroup=="goal":
            counts.append(number(word.rstrip("个组")))
        elif match.lastgroup=="option":
            options.append(number(word[2:]))
            roles.add("keep")
        else:
            need(word in LEXICON,"inverse_scope","clarify")
            roles.add(LEXICON[word])
    need("commit" not in roles,"actual","clarify")
    need(len(counts)<=1 and len(options)<=1 and None not in counts+options,"goal_size","clarify")
    need(not ({"time","count"}<=roles or {"group","pool"}<=roles),"dimension","clarify")
    need("compare" in roles or not {"keep","reset"}<=roles,"retention","clarify")
    if not counts and not last:
        need('all' in roles and remaining,'goal_size','clarify')
    base = last or Goal()
    if "all" in roles:
        need(not counts and remaining,"goal_size","clarify")
        base = Goal(absolute=remaining)
    elif counts:
        if "more" not in roles and "absolute" not in roles:
            need(False,"goal_size","clarify")
        base = Goal(extra=counts[0]) if "more" in roles else Goal(absolute=counts[0])
    kind = ("count" if "count" in roles else "minutes" if roles & {"time","whole"}
            else base.resource.split("_")[1])
    scope = ("group" if "group" in roles else "pool" if roles & {"pool","time","whole","count"}
             else base.resource.split("_")[0])
    keep = "keep" in roles or (base.keep and "reset" not in roles)
    option = options[0] if options else base.option if keep else None
    return replace(base,resource=scope+"_"+kind,keep=keep,option=option,
                   whole=kind=="minutes" and ("whole" in roles or base.whole),compare="compare" in roles)
