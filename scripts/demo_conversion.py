"""Small interactive example for checking a conflict without evaluation data."""
from scripts.sensitivity_runner import session

QUESTIONS = (
    "上月环比接单中修复比例",
    "假设每单要1小时，共2小时，每组最多1小时，哪些组能达标",
    "按核准数据算",
    "总工时改为90分钟",
    "只按我的假设算",
)


def example():
    periods = ["2026-02-01","2026-03-01"]
    terms = dict(done=["修复"],work=["接单"],minutes=["核准作业分钟"],units=["核准调整次数"])
    rows = []
    for group,count,minutes in (("g_a",6,120),("g_b",6,60),("g_c",4,30)):
        for i,p in enumerate(periods):
            rows.append(dict(period=p,group=group,done=count if i else 3,work=10,minutes=minutes,units=2))
    return dict(terms=terms,pair=["done","work"],periods=periods,as_of="2026-04-18",
                target=["higher",80],effort=["minutes","units"],rows=rows)


if __name__=="__main__":
    dialogue,source = session(example())
    for text in (*QUESTIONS[:3],"总工时改为119分钟","最少还要增加多少分钟才能再多一组达标",
                 "保留原分配，再多一组达标最少加多少分钟","只按我的假设算",
                 "最少还要增加多少分钟才能再多一组达标"):
        before = len(source.log)
        answer = dialogue.start(text)
        print(f"\n问　{text}（新增读取 {len(source.log)-before}）")
        for line in answer["lines"]:
            print(line["text"])
