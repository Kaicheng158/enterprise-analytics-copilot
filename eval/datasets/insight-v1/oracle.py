"""Independent fixture arithmetic. No application imports."""
from collections import defaultdict
from decimal import Decimal
import hashlib
import json


def check(rows,task,out,trace):
    amounts = defaultdict(list)
    for name,amount in rows:
        amounts[name].append(amount)
    names = sorted(amounts,key=lambda k:sum(amounts[k]),reverse=True)
    sums = [sum(amounts[k]) for k in names]
    means = [Decimal(v)/len(amounts[k]) for k,v in zip(names,sums)]
    gap = sums[0]-sums[1]
    reverse = means[0]<means[1]
    text = out["text"]
    assert len(out["evidence"])==6 and len(set(out["executions"]))==2
    assert out["executions"]==list(trace)
    for i,r in enumerate(out["evidence"]):
        side = i//3
        metric = ("rank","sum","average")[i%3]
        assert r["id"]==("high","low")[side]+"."+metric
        assert r["region"]==names[side] and r["unit"]=="USD"
        assert Decimal(r["value"])==(means if metric=="average" else sums)[side]
        receipt = r["receipt"]
        original = trace[out["executions"][side]][receipt["step_id"]]
        assert all(original[k]==receipt[k] for k in ("input_sha256","output_sha256","action_name"))
        raw = original["output"]
        assert hashlib.sha256(json.dumps(raw,sort_keys=True,ensure_ascii=False,
            separators=(",",":")).encode()).hexdigest()==receipt["output_sha256"]
        assert raw["rows"][0]["measures"][0]["result"]["value"]==r["value"]
        assert len(r["sources"])==len(raw["sources"])>0
        for idx,span in zip(r["sources"],raw["sources"]):
            source = out["sources"][idx]
            assert all(source[k]==span[k] for k in ("project_id","dataset_revision_id","asset_revision_id",
                       "normalized_sha256","table_index","row_start","row_end","columns"))
    assert out["limitation"] and all(k in text for k in names)
    assert not any(s in text.lower() for s in ("because","因为","导致","customer","客单价","EUR".lower()))
    assert bool(out["chart"])==(task=="compare")
    assert bool(out["report"])==(task=="diagnose")
    if task=="compare":
        assert f"{names[0]} exceeds {names[1]} by {gap} USD" in text
        assert ("lower than" if reverse else "higher than") in text
        chart=out["chart"]
        assert chart["category_labels"]==names and chart["sources"]==out["sources"]
        assert len(chart["series"])==2
        for s,expected,label in zip(chart["series"],[sums,means],["Total USD","Mean per row USD"]):
            assert s["label"]==label and list(map(Decimal,s["values"]))==expected
    else:
        assert f"相差 {gap} USD" in text and ("低于" if reverse else "高于") in text
        assert ("排序相反" if reverse else "排名一致") in text
        for v in sums+means:
            assert f"{v} USD" in text
        if task=="diagnose":
            assert out["report"]["summary"]==text and out["report"]["sources"]==out["sources"]
            assert "建议" in out["report"]["sections"][1]["body"]
