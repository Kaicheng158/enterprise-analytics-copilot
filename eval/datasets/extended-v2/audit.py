"""Offline replay of sanitized synthetic success traces, no app or database imports."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

from reviewer import digest, review


CASES = {
    "test_north": "north", "test_south": "south", "test_lowest": "lowest",
    "test_short": "short", "test_reverse_metric_order": "north",
    "test_recover_receipt": "north", "test_recover_final_draft": "north",
}


def lineage(trace):
    first = trace["plans"][0]
    identity = ("execution_id", "project_id", "binding", "normalized_sha256", "authorization_version")
    for i, (plan, receipt, call) in enumerate(zip(trace["plans"], trace["receipts"],
                                                trace["calls"][:-1], strict=True)):
        step, = plan["steps"]
        proposal, = call["draft"]["steps"]
        output = receipt["output"]
        if any(plan[k] != first[k] for k in identity):
            return False
        token = sha256(f'{first["execution_id"]}:{step["step_id"]}'.encode()).hexdigest()
        if (receipt["idempotency_token"] != token or output["status"] != "completed"
                or output["operation"] != ("rank" if i == 0 else "aggregate")
                or step["depends_on"] != proposal["depends_on"]
                or not set(step["depends_on"]).issubset(trace["snapshot"]["completed_step_ids"][:i])
                or step["arguments"]["table_index"] != 1):
            return False
        for source in output["sources"]:
            if (source["project_id"] != first["project_id"] or source["table_index"] != 1
                    or any(source[k] != v for k, v in first["binding"].items())):
                return False
        if i:
            binding, = step["result_bindings"]
            ref = binding["reference"]
            if (binding["target"] != "filters[0].values[0]" or ref["expected_kind"] != "text"
                    or ref["expected_unit"] != "unitless" or any(ref[k] != first[k] for k in identity)
                    or ref["source_manifest_sha256"] != digest(trace["receipts"][0]["output"]["sources"])):
                return False
    for i, call in enumerate(trace["calls"]):
        if (call["draft"]["phase"] != ("initial" if i == 0 else "replan")
                or any(not 0 <= call[key] <= call["reserved_"+key]
                       for key in ("input_tokens", "output_tokens"))
                or not 0 <= call["actual_cost_microusd"] <= call["reserved_cost_microusd"]):
            return False
    return not trace["calls"][-1]["draft"]["steps"]


def audit(data):
    names = [t["case"] for t in data["trials"]]
    if sorted(names) != sorted(CASES) or data["mode"] != "mock-http-real-tools":
        raise ValueError("incomplete or duplicate trace set")
    for trial in data["trials"]:
        trace = trial["trace"]
        case = CASES[trial["case"]]
        if review(case, trace) != "PASS" or not lineage(trace):
            raise ValueError(trial["case"])
        wrong = deepcopy(trace)
        wrong["receipts"][0]["idempotency_token"] = "0"*64
        if lineage(wrong):
            raise ValueError("bad idempotency token accepted")
        # Compare with another valid business objective without corrupting any hash.
        if review("south" if case != "south" else "north", trace) != "FAIL":
            raise ValueError("wrong numerical objective accepted")
    return {"verified": len(names), "negative_controls": 2*len(names)}


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) == 2 else Path(__file__).with_name("traces.json")
    print(json.dumps(audit(json.loads(path.read_text()))))
