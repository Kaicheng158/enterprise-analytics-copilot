from pathlib import Path
import json
import tempfile
import unittest
from backend.synthesis.response_review import diagnose_v1, record_once, ReviewError
from scripts.insight_review import oracle
from scripts.run_insight_live import SLOTS


def envelope(draft):
    return dict(model="deepseek-flash",choices=[dict(finish_reason="stop",message=dict(
        role="assistant",content=json.dumps(draft)))],
        usage=dict(prompt_tokens=348,completion_tokens=85,total_tokens=433))


class ReviewTests(unittest.TestCase):
    def test_fields(self):
        for slot in SLOTS:
            expected=oracle(slot)
            raw=json.dumps(envelope(expected)).encode()
            self.assertEqual(diagnose_v1(raw,expected)["draft"],expected)
            for name in expected:
                bad=json.dumps(envelope(dict(expected,**{name:"private-text"}))).encode()
                with self.assertRaisesRegex(ReviewError,"draft[.]"+name):
                    diagnose_v1(bad,expected)

    def test_provider(self):
        expected=oracle(SLOTS[0])
        for name,value in (("model","unknown"),("choices",[]),("usage",{})):
            obj=envelope(expected)
            obj[name]=value
            with self.assertRaisesRegex(ReviewError,"envelope[.]"+name):
                diagnose_v1(json.dumps(obj).encode(),expected)
        for content,code in (("", "message.content"),('{"a":1,"a":2}',"draft.json"),
                             ('{"a":NaN}',"draft.json"),("[]","draft.type")):
            obj=envelope(expected)
            obj["choices"][0]["message"]["content"]=content
            with self.assertRaisesRegex(ReviewError,code):
                diagnose_v1(json.dumps(obj).encode(),expected)

    def test_failure_capture(self):
        expected=oracle(SLOTS[0])
        raw=json.dumps(envelope(dict(expected,gap="DO_NOT_LOG"))).encode()
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ReviewError,"draft.gap"):
                record_once(folder,b"synthetic",raw,expected)
            path,=Path(folder).iterdir()
            self.assertEqual((path/"response.bin").read_bytes(),raw)
            log=(path/"diagnostic.json").read_text()
            self.assertNotIn("DO_NOT_LOG",log)
            self.assertEqual(json.loads(log)["field"],"gap")
            with self.assertRaises(FileExistsError):
                record_once(folder,b"synthetic",raw,expected)
