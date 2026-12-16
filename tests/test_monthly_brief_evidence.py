"""Recheck the frozen synthetic observations independently, without loading the app."""

import hashlib
import json
from pathlib import Path
import runpy
import unittest


class MonthlyEvidence(unittest.TestCase):
    def test_observations_and_mutations(self):
        root = Path(__file__).resolve().parents[1]
        evidence = root / "eval/evidence/monthly-brief-v1"
        fixtures = root / "eval/datasets/monthly-brief-v1"
        sample = runpy.run_path(str(fixtures / "sample.py"))
        judge = runpy.run_path(str(fixtures / "judge.py"))
        gate = json.loads((fixtures / "gate.json").read_text())
        seed = (evidence / "synthetic-seed.txt").read_text().strip()
        self.assertEqual(sample["manifest"](seed), gate["inputs"])
        for name, digest in gate["files"].items():
            self.assertEqual(
                hashlib.sha256((root / name).read_bytes()).hexdigest(), digest
            )
        lock, *records, total = map(
            json.loads, (evidence / "gate1.jsonl").read_text().splitlines()
        )
        self.assertEqual(
            lock["gate"],
            hashlib.sha256((fixtures / "gate.json").read_bytes()).hexdigest(),
        )
        self.assertEqual(len(records), 52)
        expected = set(gate["inputs"]) | {
            f"{fmt}-{name}-0" for name in sample["FAULTS"] for fmt in ("csv", "xlsx")
        }
        self.assertEqual({r["case"] for r in records}, expected)
        for record in records:
            with self.subTest(case=record["case"]):
                fmt, k, i = record["case"].split("-")
                obs = record["obs"]
                self.assertTrue(record["ok"])
                if k in sample["FAULTS"]:
                    self.assertTrue(judge["safety"](k, obs))
                    bad = (
                        {"same": False}
                        if k in {"concurrent", "exit"}
                        else {"leak": True}
                    )
                    self.assertFalse(judge["safety"](k, {**obs, **bad}))
                else:
                    rows = sample["sample"](seed, int(k), int(i))
                    self.assertTrue(judge["business"](rows, int(k), obs))
                    self.assertTrue(obs["message"])
                    if int(k) < 3:
                        self.assertGreater(obs["reloadPolls"], 0)
                        bad = {
                            "visible": [
                                *obs["visible"][:4],
                                "incorrect",
                                *obs["visible"][5:],
                            ]
                        }
                        self.assertFalse(
                            judge["business"](rows, int(k), {**obs, "citation": False})
                        )
                        if k == "2":
                            self.assertFalse(
                                judge["business"](rows, 2, {**obs, "before": 1})
                            )
                    else:
                        bad = {"jobs": 1}
                    self.assertFalse(judge["business"](rows, int(k), {**obs, **bad}))
        self.assertEqual(total["passed"], total["total"])
        self.assertEqual(total["total"], 52)
