"""Synthetic joint limits with two incomparable portfolios and an event budget."""
from scripts.spoken_runner import session

QUESTIONS = (
    "上月环比接单中修复比例",
    "共10分钟，每组最多5分钟，总共最多6次，哪些组能达标",
    "最少还要增加多少分钟才能再多一组达标",
    "共享和每组上限都可以调整，有哪些方案",
    "优先少加共享工时",
    "改为优先少加每组工时",
    "取消偏好",
)


def example():
    periods = ["2026-02-01","2026-03-01"]
    terms = dict(done=["修复"],work=["接单"],minutes=["核准作业分钟"],units=["核准调整次数"])
    rows = []
    for group,gap,cost in (("g_a",5,2),("g_b",3,7),("g_c",3,7),("g_d",1,11)):
        for i,p in enumerate(periods):
            rows.append(dict(period=p,group=group,done=8-gap if i else 7,work=10,minutes=cost,units=gap))
    return dict(rows=rows,terms=terms,pair=["done","work"],periods=periods,as_of="2026-04-18",
                target=["higher",80],effort=["minutes","units"],capacity=None)


if __name__=="__main__":
    dialogue,source = session(example())
    for text in (*QUESTIONS,"能不能把两个方案里最小的增量合在一起",
                 "在刚才基础上，共享再加1分钟呢","共享加8分钟，每组加6分钟，够吗",
                 "如果各组用时都增加10%，哪些组合仍能达标","那30%呢","再核验原候选",
                 "各组用时增加10%，同时共享工时减少10%","只说最稳的方案和原因",
                 "展开复核","更正，共享工时改为增加5%","再核验原候选",
                 "每单耗时增加一成，总工时上限减少一成","回到原案",
                 "如果每单都慢一成，大家可用的总时间也少一成，还能保住哪两组？",
                 "按效率算","每单慢半成","取消","再核验原候选"):
        before = len(source.log)
        answer = dialogue.start(text)
        print(f"\n问　{text}（新增读取 {len(source.log)-before}）")
        if answer.get("question"):
            print(answer["question"])
        for line in answer.get("lines",[]):
            print(line["text"])
