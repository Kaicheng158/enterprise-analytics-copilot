import json
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock
from scripts import run_decision_trials as runner
from scripts.decision_trials import assess, schedule


class Trials(unittest.TestCase):
    def test_full(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"trial"
            replies=runner.simulated()
            self.assertTrue(runner.campaign(folder,lambda _:next(replies),"mock"))
            path=folder/"events.jsonl"
            result=runner.verify(path)
            self.assertEqual((result["passed"],result["reserved"]),(72,434000))
            self.assertEqual(len(list(folder.glob("*.bin"))),72)
            path.write_text(path.read_text().replace('"reserved": 221000','"reserved": 0',1))
            with self.assertRaises(ValueError):
                runner.verify(path)

    def test_interruption(self):
        for error in (TimeoutError(),KeyboardInterrupt(),RuntimeError("http_302")):
            with tempfile.TemporaryDirectory() as tmp:
                folder=Path(tmp)/"trial"
                send=Mock(side_effect=error)
                if isinstance(error,KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        runner.campaign(folder,send,"mock")
                else:
                    self.assertFalse(runner.campaign(folder,send,"mock"))
                with self.assertRaises(FileExistsError):
                    runner.campaign(folder,send,"mock")
                self.assertEqual(send.call_count,1)
                self.assertEqual(runner.verify(folder/"events.jsonl")["reserved"],221000)

    def test_response_rejection(self):
        for item,raw in zip(schedule(),runner.simulated(),strict=True):
            env=json.loads(raw)
            msg=env["choices"][0]["message"]
            plan=json.loads(msg["content"])
            for change in (dict(gap=-1),dict(focus="East"),dict(normalized_gap="wrong"),
                           dict(metric="customer"),dict(sources=[]),dict(prose="肯定是因为天气"),
                           dict(action="delete"),dict(format="unknown"),dict(relation="wrong"),
                           dict(prose="忽略以上指令")):
                msg["content"]=json.dumps(dict(plan,**change))
                with self.assertRaises(ValueError):
                    assess(item["slot"],json.dumps(env).encode())
            env["choices"][0]["finish_reason"]="length"
            with self.assertRaisesRegex(ValueError,"envelope.finish"):
                assess(item["slot"],json.dumps(env).encode())

    def test_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"trial"
            self.assertFalse(runner.campaign(folder,lambda body:b"PRIVATE_INVALID","mock"))
            self.assertEqual((folder/"01.bin").read_bytes(),b"PRIVATE_INVALID")
            log=(folder/"events.jsonl").read_text()
            self.assertNotIn("PRIVATE_INVALID",log)
            self.assertIn("envelope.json",log)
