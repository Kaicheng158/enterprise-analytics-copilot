from unittest import TestCase

from scripts.time_review import ROOT, read, render


class TimeReviewTests(TestCase):
    def test_all_answerable_prompts_and_both_responses_are_blinded(self):
        packet, key = render()
        self.assertEqual(len({r["index"] for r in key}), 84)
        self.assertEqual(packet.count("### 回答 "), 168)
        for field in ("segment", "old", "composition", "ticket", "stale_clarification",
                      "earlier", "directed", "labels.json", "comparison"):
            self.assertNotIn(field, packet)
        data = read(ROOT/"inputs.json")
        records = {k:read(ROOT/(k+".json")) for k in ("old", "segment")}
        for row, task in zip(key, packet.split("## 问题 ")[1:], strict=True):
            index = row["index"]
            pos = data["order"].index([index,0])
            for op, text in data["cases"][index]["turns"]:
                if op != "replay":
                    self.assertIn(text, task)
            self.assertEqual(sorted(row["mapping"]), [["old"], ["segment"]])
            for (arm,), section in zip(row["mapping"], task.split("### 回答 ")[1:], strict=True):
                for turn in records[arm][pos]["turns"]:
                    answer = turn["answer"]
                    if answer["status"] == "clarify":
                        self.assertIn(answer["question"], section)
                    for line in answer.get("lines", []):
                        self.assertIn(line["text"], section)
