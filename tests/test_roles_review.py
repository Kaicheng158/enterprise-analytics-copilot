from unittest import TestCase

from scripts.roles_review import DIMENSIONS, ROOT, read, render


class ReviewTests(TestCase):
    def test_blinding_coverage_and_unchanged_answers(self):
        packet, key = render()
        self.assertEqual(len({row["index"] for row in key}), 18)
        self.assertEqual(packet.count("### 回答 "), 24)
        self.assertEqual(packet.count("优先选择及原因"), 6)
        self.assertTrue(all(packet.count(d+" ___") == 24 for d in DIMENSIONS))
        for field in ("segment", "composition", "legacy", "priority_", "ticket",
                      "labels.json", "family", "hard", "wrong_execution"):
            self.assertNotIn(field, packet)
        data = read(ROOT/"inputs.json")
        runs = {arm: read(ROOT/(arm+".json")) for arm in ("composition", "segment")}
        for row, text in zip(key, packet.split("## 问题 ")[1:], strict=True):
            index = row["index"]
            pos = data["order"].index([index, 0])
            self.assertIn(data["cases"][index]["turns"][0][1], text)
            self.assertEqual(sorted(sum(row["mapping"], [])), ["composition", "segment"])
            for arms, section in zip(row["mapping"], text.split("### 回答 ")[1:], strict=True):
                for arm in arms:
                    response = runs[arm][pos]["turns"][0]["answer"]
                    for line in response["lines"]:
                        self.assertIn(line["text"], section)
