"""Offline subprocess. Only the synthetic source sees raw cells."""
from datetime import date
import json
import sys
from time import perf_counter_ns

from backend.discovery.core import Catalog
from backend.discovery.investigation import investigate
from scripts.contrast_runner import Source


class Observed(Source):
    def __init__(self, rows):
        super().__init__(rows)
        self.log = []

    def read(self, name, split, catalog):
        if split:
            from backend.discovery.core import digest
            buckets = {}
            for row in self.rows:
                group = buckets.setdefault(row["group"], {})
                p = row["period"]
                group[p] = group.get(p, 0) + row[name]
            values = {g:tuple(v[p] for p in catalog.periods if p in v) for g,v in buckets.items()}
            receipt = digest([self.rows,name,"split"])
        else:
            values, receipt = super().read(name, False, catalog)
        self.log.append([name,split,receipt])
        return values, receipt


def run(data, arm):
    source = Observed(data["rows"])
    catalog = Catalog(tuple(data["periods"]), tuple(data["units"].items()),
                      tuple(map(tuple, data["pairs"])), allow_mix=True)
    start = perf_counter_ns()
    answer = investigate(data["question"], catalog, data["terms"],
                         date.fromisoformat(data["as_of"]), source, policy=arm)
    return dict(answer=answer, reads=source.log, us=(perf_counter_ns()-start)//1000)


if __name__ == "__main__":
    for line in sys.stdin:
        try:
            print(json.dumps(run(**json.loads(line))))
        except Exception as error:
            print(json.dumps(dict(error=type(error).__name__)))
