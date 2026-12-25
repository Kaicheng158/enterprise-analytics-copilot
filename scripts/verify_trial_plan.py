"""Offline VAL-02 v1 allocation and scoring aid. No recruitment, calls or sign-off.

Only transcribe anonymised, independently reviewed marks, never answers or logs.
A/B are allocation strata, not named industries. Keep the draw and evidence private.
"""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
from statistics import median
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

ARMS = ("assistant", "ordinary", "skilled")
VARIANTS = "XYZ"
# docs/uat-operations.md §3. A = rows 1,4,5. The organiser draws the A/B mapping.
ORDERS = ("AX OY SZ", "AY SX OZ", "OX AZ SY", "OZ SX AY", "SY AZ OX", "SZ OY AX")
VERSION = "VAL-02/v1"
Seconds = Annotated[int, Field(ge=0, le=300)]
Alerts = Annotated[int, Field(ge=0, le=3)]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Facts(StrictModel):
    # Omitted or incorrect = false. For Z, w1/delta require the exact gap and rows.
    weeks: bool
    top_product: bool
    units: bool
    w0: bool
    w1: bool
    delta: bool


class Marks(StrictModel):
    # Seconds include waits and corrections. Count retries in submissions.
    phase1_s: Seconds
    phase2_s: Seconds
    phase1_submissions: Annotated[int, Field(ge=0, le=3)]
    phase2_submissions: Annotated[int, Field(ge=0, le=2)]
    facts: Facts
    # Reviewer checks scope, traceable rows, rules, ranking, deadlines and prerequisites.
    evidence_ok: bool
    # Locked, deduplicated top three only. X has two possible hits, Y/Z one handling check.
    x_hits: Annotated[int, Field(ge=0, le=2)] | None
    yz_handled: bool | None
    unprompted_x_hits: Annotated[int, Field(ge=0, le=2)] | None
    alerts: Alerts
    false_alerts: Alerts
    valid_first_recommendation: bool
    choice: Literal["as_is", "modified", "defer", "reject", "not_applicable", "request_data", "missing"]
    reason_recorded: bool
    # All attempts in one agreed currency. Unknown stays null.
    cost_cents: Annotated[int, Field(ge=0)] | None


class Slot(StrictModel):
    row: int
    position: int
    industry: str
    arm: str
    variant: str
    status: Literal["not_run", "submitted", "timeout", "abandoned", "not_submitted",
                    "hard_stop", "incomparable"]
    review: Literal["agreed", "adjudicated", "pending"] | None
    marks: dict


class Batch(StrictModel):
    version: Literal["VAL-02/v1"]
    slots: Annotated[list[Slot], Field(min_length=18, max_length=18)]


def allocation():
    arms = dict(zip("AOS", ARMS))
    plan = [dict(row=i, position=j, industry="A" if i in (1, 4, 5) else "B",
                 arm=arms[arm], variant=variant)
            for i, order in enumerate(ORDERS, 1)
            for j, (arm, variant) in enumerate(order.split(), 1)]
    for key, groups, count in (("row", range(1, 7), 1), ("position", range(1, 4), 2)):
        for field, levels in (("arm", ARMS), ("variant", VARIANTS)):
            expected = Counter({pair: count for pair in product(groups, levels)})
            if Counter((s[key], s[field]) for s in plan) != expected:
                raise ValueError("Unbalanced allocation")
    observed = Counter((s["industry"], s["arm"], s["variant"]) for s in plan)
    if observed != Counter(product("AB", ARMS, VARIANTS)):
        raise ValueError("Unbalanced industry allocation")
    return plan


def empty_marks():
    return {**dict.fromkeys(Marks.model_fields), "facts": dict.fromkeys(Facts.model_fields)}


def template():
    return dict(version=VERSION, slots=[
        dict(**slot, status="not_run", review=None, marks=empty_marks()) for slot in allocation()
    ])


def checked_marks(s):
    unscored = s.status in ("not_run", "hard_stop", "incomparable")
    if unscored or s.review == "pending":
        if s.marks != empty_marks() or (unscored and s.review):
            raise ValueError("Unscored slot must retain blank marks and its original status")
        return None
    if not s.review:
        raise ValueError("Independent review status required")
    m = Marks.model_validate(s.marks)
    if s.status == "timeout" and 300 not in (m.phase1_s, m.phase2_s):
        raise ValueError("Timeout without a phase reaching its limit")
    second_answer = any(m.facts.model_dump().values()) or m.choice != "missing"
    if s.status == "not_submitted" and second_answer:
        raise ValueError("Unsubmitted answers cannot score facts or choices")
    if not m.phase1_submissions and (s.status == "submitted" or m.alerts or m.yz_handled
                                     or m.valid_first_recommendation or m.evidence_ok
                                     or m.phase2_submissions or second_answer):
        raise ValueError("Missing first submission")
    # Only the assistant can verify existing results without another active submission.
    if s.arm != "assistant" and not m.phase2_submissions and (s.status == "submitted" or second_answer):
        raise ValueError("Missing second prompt")
    if m.false_alerts > m.alerts:
        raise ValueError("Too many false alerts")
    if s.variant == "X":
        # A real alert can lack a traceable next step, but X has only two real alerts.
        if m.yz_handled is not None or m.x_hits is None or not m.x_hits <= m.alerts - m.false_alerts <= 2:
            raise ValueError("Invalid X marks")
        if m.x_hits and not m.valid_first_recommendation:
            raise ValueError("An effective X finding requires an actionable recommendation")
        if s.arm == "assistant":
            if m.unprompted_x_hits is None or m.unprompted_x_hits > m.x_hits:
                raise ValueError("Invalid unprompted count")
        elif m.unprompted_x_hits is not None:
            raise ValueError("Only the assistant has unprompted marks")
    elif (m.x_hits is not None or m.unprompted_x_hits is not None or m.yz_handled is None
          or m.alerts != m.false_alerts or (m.yz_handled and m.alerts)):
        raise ValueError("Invalid Y/Z marks; a correct gap is not an alert")
    recommendation_choice = m.choice in ("as_is", "modified", "defer", "reject")
    if m.choice != "missing" and m.valid_first_recommendation != recommendation_choice:
        raise ValueError("Choice inconsistent with first recommendation")
    return m


def timing(attempts):
    raw = [m.phase1_s + m.phase2_s for _, m, _ in attempts]
    successes = [seconds for seconds, (_, _, ok) in zip(raw, attempts) if ok]
    penalised = [seconds if ok else 600 for seconds, (_, _, ok) in zip(raw, attempts)]
    return dict(scored=len(attempts), completed=len(successes), raw_s=raw, penalised_s=penalised,
                median_s=median(penalised) if penalised else None,
                success_median_s=median(successes) if successes else None)


def summarise(slots):
    attempts = []
    invalid_timing = 0
    for s in slots:
        m = checked_marks(s)
        if m is None:
            continue
        # A failed first phase can leave the second untouched. Never impute a clock
        # for an untimed observation or let missing time improve a comparison.
        second_started = (s.status == "submitted" or m.phase2_submissions
                          or any(m.facts.model_dump().values()) or m.choice != "missing")
        if not m.phase1_s or (second_started and not m.phase2_s):
            invalid_timing += 1
            continue
        ok = (s.status == "submitted" and all(m.facts.model_dump().values()) and m.evidence_ok
              and (m.x_hits == 2 or m.yz_handled) and not m.false_alerts
              and m.choice != "missing" and m.reason_recorded)
        attempts.append((s, m, ok))
    result = dict(planned=6, statuses=dict(Counter(s.status for s in slots)), invalid_timing=invalid_timing,
                  pending=sum(s.review == "pending" for s in slots), scored=len(attempts),
                  targets=dict(facts=36, x_hits=4, y_correct=2, z_correct=2, completed=6))
    if not attempts:
        return result
    marks = [m for _, m, _ in attempts]
    by_variant = {v: timing([a for a in attempts if a[0].variant == v]) for v in VARIANTS}
    x, y, z = ([m for s, m, _ in attempts if s.variant == v] for v in VARIANTS)
    alerts = sum(m.alerts for m in marks)
    false = sum(m.false_alerts for m in marks)
    valid = sum(m.valid_first_recommendation for m in marks)
    selected = sum(m.choice in ("as_is", "modified") for m in marks)
    times = timing(attempts)
    complete = len(attempts) == 6
    costs = [m.cost_cents for m in marks]
    result.update(
        facts=sum(sum(m.facts.model_dump().values()) for m in marks),
        x_hits=sum(m.x_hits for m in x) if x else None,
        y_correct=sum(m.yz_handled for m in y) if y else None,
        z_correct=sum(m.yz_handled for m in z) if z else None,
        false_alerts=false, alerts=alerts, false_rate=false / alerts if alerts else None,
        y_false_rounds=sum(bool(m.false_alerts) for m in y) if y else None,
        valid_first=valid, selected=selected, simulated_rate=selected / valid if valid else None,
        selected_per_planned=selected / 6 if complete else None,
        valid_first_per_planned=valid / 6 if complete else None,
        choices=dict(Counter(m.choice for m in marks)),
        cost_per_success_cents=(sum(costs) / times["completed"]
                                if complete and times["completed"] and None not in costs else None),
        by_variant=by_variant,
        first=timing([a for a in attempts if a[0].position == 1]),
        later=timing([a for a in attempts if a[0].position > 1]),
        **times,
    )
    if slots[0].arm == "assistant" and x:
        result["unprompted_x_hits"] = sum(m.unprompted_x_hits for m in x)
        result["prompted_x_hits"] = result["x_hits"] - result["unprompted_x_hits"]
    if not complete:
        result["median_s"] = None  # No six-run primary estimate.
    return result


def score(data):
    slots = Batch.model_validate(data).slots
    for s, expected in zip(slots, allocation(), strict=True):
        if s.model_dump(include=set(expected)) != expected:
            raise ValueError("Allocation changed; keep every planned slot in original order")
    groups = {arm: summarise([s for s in slots if s.arm == arm]) for arm in ARMS}
    out = dict(version=VERSION, planned=18, scored=sum(g["scored"] for g in groups.values()),
               groups=groups, comparisons=dict.fromkeys(ARMS[1:]), decision="hold")
    if out["scored"] != 18 or not all(groups[arm]["median_s"] for arm in ARMS[1:]):
        return out
    assistant = groups["assistant"]
    for arm in ARMS[1:]:
        baseline = groups[arm]["median_s"]
        elapsed = assistant["median_s"]
        out["comparisons"][arm] = dict(
            saving=(baseline - elapsed) / baseline, meets_20_percent=5 * elapsed <= 4 * baseline,
            # Same participant, different files. Not paired same-task evidence.
            row_delta_s=[a - b for a, b in zip(assistant["penalised_s"], groups[arm]["penalised_s"])],
        )
    if assistant["completed"] == 6 and all(c["meets_20_percent"] for c in out["comparisons"].values()):
        out["decision"] = "independent_review_only"
    else:
        out["decision"] = "below_threshold"
    return out


def unique_keys(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate JSON key")
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--template", action="store_true", help="Print a blank organiser-only JSON form")
    mode.add_argument("--score", type=Path, help="Read authorised, anonymised reviewer marks locally")
    args = parser.parse_args()
    try:
        if args.score:
            form = json.loads(args.score.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
        else:
            form = template()
        print(json.dumps(form if args.template else score(form), indent=2, allow_nan=False))
    except ValidationError as error:
        parser.error(f"Invalid form ({error.error_count()} validation errors); check fields and types")
    except (OSError, UnicodeError, json.JSONDecodeError):
        parser.error("Cannot read UTF-8 JSON form")
    except ValueError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
