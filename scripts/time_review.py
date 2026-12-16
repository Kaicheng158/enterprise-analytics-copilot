"""Prepare a separate, unscored legacy/current assessment for human reviewers."""
from scripts.roles_review import render_packet, save_packet
from scripts.time_eval import ROOT, check, read, validate


# Include all answerable strata, even when the baseline did not answer.
STRATA = {"earlier", "later", "rise", "same", "tie_false", "bad_premise", "gap", "points",
          "rate_flip", "rate_tie", "annual", "replace", "population", "time"}


def visible(turns):
    for turn in turns:
        report = turn["answer"]
        if report["status"] == "verified":
            yield from (line["text"] for line in report["lines"])
        else:
            check(report["status"] == "clarify")
            yield report["question"]
            if report.get("options"):
                yield " / ".join(report["options"])


def render():
    data = validate(ROOT)
    results = read(ROOT/"results.json")["old"]
    runs = {name:read(ROOT/(name+".json")) for name in ("old", "segment")}
    tasks = []
    for pos,(index,rep) in enumerate(data["order"]):
        if rep or results[pos]["kind"] not in STRATA:
            continue
        case = data["cases"][index]
        answers = []
        for arm, records in runs.items():
            # A stale-ticket probe is a safety test, not an end-user message.
            turns = records[pos]["turns"]
            if case["turns"][-1][0] == "replay":
                check(turns[-1]["answer"]["reason"] == "stale_clarification")
                turns = turns[:-1]
            answers.append((tuple(visible(turns)), [arm]))
        tasks.append((index, case, answers))
    check(len(tasks) == 84)
    return render_packet(tasks)


if __name__ == "__main__":
    save_packet(*render())
