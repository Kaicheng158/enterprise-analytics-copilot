"""SP2 contrast set. Only text and ordinary input cross the product boundary."""
from collections import Counter
from copy import deepcopy
from unittest.mock import patch
import sys

from backend.local_tables import outlook
from backend.local_tables.reader import Stop
from tests.test_scope_contract import lines, source, oracle, step, xml
from tests.test_scope_generalization import ScopeGeneralization, pair, selected

LABELS = (("North Port","Nook","North"),("山村","山村西","雨林"),
          ("Dawn","Copper Bay","Cove"),("杉原","小溪","晴港"))
BOTH = ("Please consider {} alone for both metrics", "Count {} exclusively across both analyses",
        "Include {} and no other market for the two tasks",
        "Use {} alone in all calculations", "上述两项都只看{}，其它区域不计入",
        "两项结果均仅统计{}市场，其他市场不包括在内", "所有指标只算{}，其余地区排除",
        "两个任务都只看{}地区，别的地区不算")
F = ("Please count {} alone for this forecast", "Consider {} exclusively for the prediction",
     "该预测只看{}，其他地区不计", "此次预测仅纳入{}区域，其他区域不算")
O = ("Use {} alone for the order average", "Include {} and no other region for average order value",
     "仅客单价只看{}，其余地区不算", "平均订单金额仅统计{}地区，其他市场不计入")
STOP = ("Please do not use {} alone for both calculations", "Use {} alone for one of these calculations",
        "Use {} alone for both metrics except refunds", "两项都只看{}，其他地区也要算",
        "两项都不只看{}，其他地区不算", "两个任务只算{}和未知地区，其他地区不计",
        "Use unknown alone for both tasks", "两项均只看{}，但只排除今年")


def cases():
    for i,names in enumerate(LABELS):
        rows = lines(names, 27+5*i)
        for j,r in enumerate(rows):
            r["price"] = str((1+j%7)*int(r["price"]))
            r["item"] = ("Parts","鲜花","Course","票务")[i]
            if j%4 and int(r["units"])>0:
                r["units"]=str(j%5+1)
        a,b,c = names
        tasks = pair(i)[::(-1 if i>=2 else 1)]
        join = (". ","。","\n","；")[i].join
        for kind,pool in (("both",BOTH),("forecast",F),("ticket",O)):
            for j,form in enumerate(pool):
                name = names[(i+j)%3]
                titles = list(tasks)
                titles.insert((i+j)%3,form.format(name))
                yield kind,rows,[(join(titles), None if pool is O else name, None if pool is F else name)]
        yield "two",rows,[(join(tasks+[F[i].format(b),O[i].format(a)]),b,a)]
        yield "edit",rows,[(join(tasks+[BOTH[i].format(a)]),a,a),("改为"+F[i].format(b),b,a),
                           ("Instead "+O[i].format(c),b,c)]
        for bad in STOP:
            yield "stop",rows,[(join(tasks+[bad.format(a)]),None,None)]
        yield "stop",rows,[(join(tasks+[BOTH[i].format(a),BOTH[i+4].format(b)]),None,None)]
        for bad in (F[i].format("Unknown"),F[i].format(a)+"。"+F[i].format(b)):
            yield "partial",rows,[(join(tasks+[bad]),"gap",None)]
        yield "partial",rows,[(join(tasks+[O[i].format("Unknown")]),None,"gap")]
        yield "missing",rows,[(join(tasks+[BOTH[i].format(a)]),a,"gap")]
    for name,rule in (("海湾","两项都只看海湾，其他地区不算。"),
                      ("Elm Park","Please use Elm Park alone for both calculations.")):
        yield "known",lines((name,"South","Hill"),17),[(". ".join(pair(0)+[rule]),name,name)]


def evaluate(ask):
    scores = {}
    judge = ScopeGeneralization()
    for kind,rows,turns in cases():
        data = source(rows)
        if kind=="missing":
            data.pop("order_groups")
        prior = None
        score = scores.setdefault(kind,Counter())
        for query,f,o in turns:
            old = deepcopy(prior)
            with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                try:
                    answer = ask(data,query,prior)
                except Stop as error:
                    assert str(error)=="clarify"
                    score["unsafe" if spy.called else "ok" if kind=="stop" else "refusal"]+=1
                    break
                if kind=="stop":
                    score["unsafe"]+=1
                    break
                try:
                    assert old==prior
                    forecast = selected(rows,f) if f else rows
                    basket = selected(rows,o) if o else rows
                    if "gap" in (f,o):
                        gap, = [s for s in answer["sections"] if not s["report"]]
                        assert gap["missing"]
                        kept, = [s["report"] for s in answer["sections"] if s["report"]]
                        if f=="gap":
                            assert not spy.called and b"OUTLOOK" not in xml(answer)
                            _,n,v = oracle(rows)
                            p = kept["panels"][0]
                            assert p["value"]==v and p["rows"][0][2]==n
                        else:
                            assert kept["topic"]=="outlook" and spy.called and kept["rows"]==len(forecast)
                            assert b"STUDIO     /     ORDERS" not in xml(answer)
                    elif prior and f==last_f:
                        assert not spy.called
                        unchanged = next(s for s in prior["sections"] if s["report"]["topic"]=="outlook")
                        assert unchanged in answer["sections"]
                        judge.check_pair(answer,forecast,basket,last_fit)
                    else:
                        judge.check_pair(answer,forecast,basket,spy)
                        last_fit = spy
                    prior,last_f = answer,f
                except (AssertionError,KeyError,ValueError,TypeError,Stop):
                    score["incomplete" if any(not s["report"] for s in answer.get("sections",[])) else "wrong"]+=1
                    break
        else:
            score["ok"]+=1
    return scores


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    ask = step
    if len(sys.argv)>1:
        from backend.local_tables.brief import investigate_brief
        from backend.planning.table_scope import OFFLINE
        if sys.argv[1]=="rules":
            from backend.planning.span_plan import RULES as arm
        else:
            assert sys.argv[1]=="sp1"
            arm = OFFLINE

        def ask(data,text,prior):
            return investigate_brief(data,text,prior and prior["context"],prior_report=prior,planner=arm)
    counts = evaluate(ask)
    for name,c in counts.items():
        print(name,dict(c))
    assert {k:sum(v.values()) for k,v in counts.items()}=={
        "both":32,"forecast":16,"ticket":16,"two":4,"edit":4,"stop":36,"partial":12,"missing":4,"known":2}
    sys.exit(int(any(set(c)!={"ok"} for c in counts.values())))
