"""Black-box deterministic oracle. No Planner, Compiler or runtime imports."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

POLICY = json.loads(Path(__file__).with_name("gate.json").read_text())


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def review(case, trace):
    try:
        return "PASS" if valid(case, trace) else "FAIL"
    except (LookupError, TypeError, ValueError, ArithmeticError, AttributeError):
        return "FAIL"


def valid(case, trace):
    region, total, *average = POLICY["cases"][case]
    expected = {"sum": Decimal(total)}
    if average:
        expected["average"] = Decimal(average[0])
    n = 1 + len(expected)
    state = trace["snapshot"]
    budget = state["budget"]
    calls, receipts, plans = trace["calls"], trace["receipts"], trace["plans"]
    if not (len(plans) == len(receipts) == n and len(calls) == n + 1
            and state["status"] == "completed" and state["lease_owner"] is None
            and state["final_output"] == receipts[-1]["output"]
            and state["completed_step_ids"] == [r["step_id"] for r in receipts]
            and [c["draft"]["action"] for c in calls] == ["plan"] + ["continue"]*(n-1) + ["complete"]
            and budget["planner_interactions"] == n + 1 and budget["replans"] == n-1
            and budget["plan_revisions"] == budget["tool_executions"] == budget["tool_attempts"] == n
            and budget["elapsed_ms"] <= POLICY["limits"]["elapsed_ms"]):
        return False
    for key in ("input_tokens", "output_tokens", "cost_microusd"):
        count = sum(c["reserved_"+key] for c in calls)
        if count != budget["estimated_cost_microusd" if key == "cost_microusd" else key]:
            return False
    for i, call in enumerate(calls):
        if (call["execution_id"] != state["execution_id"] or call["revision_number"] != i
                or call["interaction_number"] != i+1 or call["state"] != "completed"
                or call["reserved_cost_microusd"] != 5000 or call["reserved_output_tokens"] != 800
                or digest(call["draft"]) != call["draft_sha256"]):
            return False
    parent = None
    for i, (plan, receipt) in enumerate(zip(plans, receipts)):
        step, = plan["steps"]
        output = receipt["output"]
        row, = output["rows"]
        cell, = row["measures"]
        value = cell["result"]
        args = deepcopy(step["arguments"])
        if (plan["revision_number"] != i+1 or plan["parent_revision_sha256"] != parent
                or not plan["execution_id"] == receipt["execution_id"] == state["execution_id"]
                or plan["project_id"] != output["project_id"] or plan["binding"] != args["binding"]
                or any(output[k] != v for k, v in plan["binding"].items())
                or not output["sources"] or any(s["normalized_sha256"] != plan["normalized_sha256"]
                                                for s in output["sources"])
                or receipt["step_id"] != step["step_id"] or receipt["status"] != "succeeded"
                or receipt["action_name"] != step["tool_name"] or digest(output) != receipt["output_sha256"]
                or value["unit"] != "USD" or value["kind"] != "decimal"):
            return False
        parent = digest(plan)
        draft, = calls[i]["draft"]["steps"]
        if (draft["step_id"] != step["step_id"] or draft["tool_name"] != step["tool_name"]
                or draft["arguments"] != {k:v for k,v in args.items() if k != "binding"}):
            return False
        if i == 0:
            dimension, = row["dimensions"]
            if (step["tool_name"] != "rank_dataset_revision" or args["limit"] != 1
                    or args["direction"] != ("lowest" if case == "lowest" else "highest")
                    or args["measure"] != "revenue" or args["dimension"] != "region"
                    or args["aggregation"] != "sum" or args.get("filters")
                    or dimension["key"] != "region" or dimension["result"]["value"] != region
                    or Decimal(value["value"]) != Decimal(total)):
                return False
        else:
            link, = step["result_bindings"]
            ref = link["reference"]
            spec, = args["aggregations"]
            condition, = args["filters"]
            if (step["tool_name"] != "aggregate_dataset_revision"
                    or ref["producer_step_id"] != receipts[0]["step_id"]
                    or ref["receipt_output_sha256"] != receipts[0]["output_sha256"]
                    or ref["execution_id"] != state["execution_id"] or ref["binding"] != plan["binding"]
                    or ref["selector"]["key"] != "region" or ref["selector"]["row_index"] != 0
                    or ref["selector"]["section"] != "dimensions"
                    or draft["reference_token"] != digest(ref) or spec["field"] != "revenue"
                    or condition != {"field":"region","operator":"eq","values":["__typed_result_reference__"]}
                    or spec["result_id"] != cell["key"] or args["group_by"]
                    or Decimal(value["value"]) != expected.pop(spec["function"])):
                return False
            condition["values"] = [region]
        if digest(args) != receipt["input_sha256"]:
            return False
    return not expected and parent == state["active_revision_sha256"]
