"""Run the local extended gate and save successful synthetic traces to a NEW file."""
import argparse
import json
from pathlib import Path
import unittest

from tests.db.test_extended_frontier import ExtendedTests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("choose a new evidence path")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ExtendedTests)
    names = [test.id() for test in suite]
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful() or result.skipped or result.testsRun != len(names):
        raise SystemExit(1)
    trials = ExtendedTests.evidence
    required = {"test_north", "test_south", "test_lowest", "test_reverse_metric_order",
                "test_short", "test_recover_final_draft", "test_recover_receipt"}
    if {item["case"] for item in trials} != required:
        raise SystemExit("missing required successful trajectories")
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(dict(mode="mock-http-real-tools", cases=names, trials=trials),
                  stream, sort_keys=True, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
