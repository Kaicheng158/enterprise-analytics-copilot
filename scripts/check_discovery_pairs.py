"""Verify denominators and paired answers without dropping failed attempts."""
from collections import Counter
import json
from statistics import median

from scripts.discovery_pairs import ROOT, GATE, FILES, hashes


def require(ok):
    if not ok:
        raise ValueError("pair_gate_integrity")


def check():
    require(hashes(FILES+[ROOT/"design.json", ROOT/"cases.json"]) ==
            json.loads((ROOT/"freeze.json").read_text()))
    cases = json.loads((ROOT/"cases.json").read_text())
    records = json.loads((ROOT/"results.json").read_text())
    triples = [[r["case"], r["arm"], r["rep"]] for r in records]
    require(triples == cases["schedule"] and sorted(triples) == sorted(
        [i, a, k] for i in range(24) for a in GATE["arms"] for k in range(3)))
    require(Counter(c["task"] for c in cases["cases"]) ==
            dict(open=6, alias=6, flat=6, missing=6))
    result = {}
    for arm in GATE["arms"]:
        group = [r for r in records if r["arm"] == arm]
        ok = [r for r in group if r["passed"]]
        stable = sum(len({r.get("hash") for r in group if r["case"] == i}) == 1
                     and all("hash" in r for r in group if r["case"] == i) for i in range(24))
        mutations = sum(r["rejected"] for r in ok)
        expected = 3*sum(cases["cases"][r["case"]]["task"] != "missing" for r in ok)
        result[arm] = dict(passed=len(ok), attempts=len(group), stable=stable,
                           failures=dict(Counter(r["failure"] for r in group if not r["passed"])),
                           median_us=median(r["us"] for r in group if "us" in r),
                           rejected=mutations, mutations=expected,
                           accepted=(len(ok)==72 and stable==24 and mutations==expected))
    distinct = 0
    for i, case in enumerate(cases["cases"]):
        if case["task"] != "open":
            continue
        for rep in range(3):
            pairs = {tuple(sorted(r["pair"])) for r in records if r["passed"] and
                     r["arm"] in ("early", "late") and r["case"] == i and r["rep"] == rep}
            distinct += len(pairs) == 2
    result["distinct_open"] = distinct
    result["alternative_gate"] = distinct == 18 and all(result[a]["accepted"] for a in ("early", "late"))
    return result


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
