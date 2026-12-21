"""SP1 frozen black-box cases. No plan hints or expected scopes enter the application."""
from copy import deepcopy
from unittest.mock import patch

from backend.local_tables import outlook
from backend.local_tables.reader import Stop
from tests.test_scope_contract import lines, oracle, source, step, xml
from tests.test_scope_generalization import pair, selected, ScopeGeneralization as Oracle

NAMES = (("Salt Lake", "Ridge", "Ridge Road"), ("东峡", "林港", "林港市"),
         ("Blue Moon", "Ember", "Delta"), ("南岭", "海崖", "溪谷"))
BOTH = ("For both of these metrics, include {} and no other market",
        "Across both analyses, consider {} alone", "For each calculation, count {} exclusively",
        "For the two tasks, use {} and nothing else",
        "上述两项一律只算 {} 区域", "两项分析都仅纳入{}市场", "所有指标只计{}地区", "两者均只核算 {}")
ONE = ("For the projection, use {} and no other region", "For this prediction count {} alone",
       "此次预测只算 {} 地区", "该预测仅纳入{}区域")
OTHER = ("For the order average, consider {} alone", "For average order value use {} and nothing else",
         "客单价只核算 {} 地区", "平均订单金额只计{}市场")


def sample(i):
    rows = lines(NAMES[i], 15+i)
    for j, row in enumerate(rows):
        row["price"] = str(int(row["price"])*(1+(j*7+i)%11))
        if not i%2 and j%5==0 and row["units"]=="1":
            row["units"] = "5"
        row["item"] = ("Books","配件","Tickets","花卉")[i]
    return rows


def exercise(ask, record):
    judge = Oracle()
    for i in range(4):
        rows = sample(i)
        data = source(rows)
        names = NAMES[i]
        a,b,c = names
        tasks = pair(i)[::(-1 if i>=2 else 1)]
        join = (". ","。","\n","；")[i].join

        def check(prompt, f, o, parent=None):
            with patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                answer = ask(data,prompt,parent)
                judge.check_pair(answer,selected(rows,f) if f else rows,selected(rows,o) if o else rows,spy)
                return answer

        for group, pool in (("global",BOTH),("forecast",ONE),("orders",OTHER)):
            for j, template in enumerate(pool):
                name = names[(i+j)%3]
                q = tasks.copy()
                q.insert((i+j)%3,template.format(name))
                with record(group):
                    check(join(q),None if pool is OTHER else name,None if pool is ONE else name)
        with record("split"):
            check(join(tasks+[ONE[i].format(a),OTHER[i].format(c)]),a,c)
        with record("edit"):
            first = check(join(tasks+[ONE[i].format(a)]),a,None)
            before = deepcopy(first)
            both = check("改为"+BOTH[4+i].format(b),b,b,first)
            local = check("Instead "+ONE[i].format(c),c,b,both)
            assert first==before
            assert local["sections"][int(i<2)]==both["sections"][int(i<2)]
        with record("denominator"):
            reply = ask(dict(data,order_groups=None),join(tasks+[BOTH[i].format(a)]))
            kept,missing = reply["sections"][::(-1 if i>=2 else 1)]
            assert kept["report"]["rows"]==len(selected(rows,a))
            assert missing["missing"] and missing["report"] is None
            assert b"OUTLOOK" in xml(reply) and b"STUDIO     /     ORDERS" not in xml(reply)
        for suffix in (ONE[i].format("Absent"), ONE[i].format(a)+"。"+ONE[i].format(b),
                       OTHER[i].format("Absent")):
            with record("partial"), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                r = ask(data,join(tasks+[suffix]))
                index = int(suffix==OTHER[i].format("Absent"))
                parts = r["sections"][::(-1 if i>=2 else 1)]
                assert parts[index]["report"] is None and parts[index]["missing"]==["scope"]
                assert parts[1-index]["report"]["rows"]==len(rows) and spy.called==bool(index)
                if not index:
                    assert parts[1]["report"]["panels"][0]["value"]==oracle(rows)[2]
                assert (b"STUDIO     /     ORDERS" if index else b"OUTLOOK") not in xml(r)
        for suffix in ("Do not "+BOTH[0].format(a),"两项都不要只算"+a+"地区",BOTH[i].format("Absent"),
                       BOTH[i].format(a)+"。"+BOTH[4+i].format(c),BOTH[1].format(a+" or "+b),
                       BOTH[0].format(a)+" except weekends"):
            with record("stop"), patch.object(outlook,"trajectory",wraps=outlook.trajectory) as spy:
                with judge.assertRaises(Stop) as exc:
                    ask(data,join(tasks+[suffix]))
                assert str(exc.exception)=="clarify" and not spy.called
    for label,rule in (("Iris","这两项都只算 Iris 地区。"),
                       ("Willow","For both of these calculations, use Willow and no other region.")):
        with record("known"):
            rows = lines((label,"Z","Y"),3)
            data = source(rows)
            check("。".join(pair(0)+[rule]),label,label)


if __name__ == "__main__":
    from collections import Counter
    from contextlib import contextmanager
    import sys

    if not __debug__:
        raise RuntimeError("Assertions required")
    counts, passed = Counter(), Counter()

    @contextmanager
    def record(key):
        counts[key] += 1
        try:
            yield
        except (AssertionError, Stop, KeyError, TypeError) as e:
            print("failed",key,counts[key],type(e).__name__)
        else:
            passed[key] += 1

    run = step
    if sys.argv[1:]==["--baseline"]:
        from backend.local_tables.brief import investigate_brief

        def run(data, text, parent=None):
            return investigate_brief(data,text,parent and parent["context"],prior_report=parent,planner=None)
    exercise(run,record)
    for key,n in counts.items():
        print(key,passed[key],n)
    assert counts=={"global":32,"forecast":16,"orders":16,"split":4,
        "edit":4,"denominator":4,"partial":12,"stop":24,"known":2}
    sys.exit(int(counts!=passed))
