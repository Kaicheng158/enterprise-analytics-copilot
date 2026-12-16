"""Synthetic, reproducible decision dialogue with three different leaders."""
from scripts.sensitivity_runner import session


def example():
    periods = ["2026-02-01","2026-03-01"]
    rows = []
    for g,old,new,base in [("g_a",9,3,10),("g_b",190,165,200),("g_c",120,120,400)]:
        for p,x in zip(periods,(old,new)):
            rows.append(dict(period=p,group=g,done=x,work=base))
    return dict(terms={"done":["修复"],"work":["接单"]},periods=periods,as_of="2026-04-18",
                pair=["done","work"],rows=rows,target=["higher",80])


if __name__=="__main__":
    chat, source = session(example())
    for question in ("上月环比接单中修复比例","优先查哪个组","按总体贡献看呢",
                     "谁的改善空间最大","能保证收益吗","反过来呢","组内变化最大的是谁",
                     "按时间顺序看","哪个组离目标最远","哪一组最容易达标","要补几次，净收益呢",
                     "如果只能多修复10单，哪个组能达标","哪个组最值得投入资源",
                     "每单要2小时，共10小时，哪个组能达标","总工时改成9小时"):
        before = len(source.log)
        answer = chat.start(question)
        print(f"\n问　{question}（新增读取 {len(source.log)-before}）")
        for line in answer["lines"]:
            print(line["text"])
