"""Stdin-only synthetic runner. No access to grader objects or scenario IDs."""
from fractions import Fraction
import json
import sys
from time import perf_counter_ns

from backend.discovery.contrast import contrast
from backend.discovery.core import Catalog, digest


class Source:
    def __init__(self, rows):
        self.rows = rows
        self.reads = []

    def identity(self):
        return digest(self.rows)

    def read(self, name, split, catalog):
        self.reads.append(name)
        totals = {}
        for row in self.rows:
            p = row["period"]
            totals[p] = totals.get(p, Fraction()) + row[name]
        return {"": tuple(totals[p] for p in catalog.periods if p in totals)}, digest(
            [self.rows, name, "series"])


def run(data, arm):
    source = Source(data["rows"])
    catalog = Catalog(tuple(data["periods"]), tuple(data["units"].items()))
    start = perf_counter_ns()
    answer = contrast(data["question"], catalog, data["glossary"], source, selector=arm)
    return dict(answer=answer, reads=source.reads, us=(perf_counter_ns()-start)//1000)


if __name__ == "__main__":
    for line in sys.stdin:
        try:
            print(json.dumps(run(**json.loads(line)), ensure_ascii=False))
        except Exception as exc:
            print(json.dumps(dict(error=type(exc).__name__)))
