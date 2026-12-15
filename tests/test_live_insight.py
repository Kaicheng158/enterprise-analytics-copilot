from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import run_insight_live as live


class LiveGuards(unittest.TestCase):
    def test_fail_stop(self):
        for problem in (TimeoutError(), KeyboardInterrupt(), RuntimeError("http_302")):
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/"journal"
                with patch.object(live,"send",side_effect=problem) as send:
                    if isinstance(problem,KeyboardInterrupt):
                        with self.assertRaises(KeyboardInterrupt):
                            live.execute(p,send,"mock")
                    else:
                        self.assertFalse(live.execute(p,send,"mock"))
                    with self.assertRaises(FileExistsError):
                        live.execute(p,send,"mock")
                    self.assertEqual(send.call_count,1)
                self.assertEqual(live.audit(p)["reserved_micro_usd"],218000)
                p.write_text(p.read_text().replace("218000","215000"))
                with self.assertRaises(ValueError):
                    live.audit(p)

    def test_gate(self):
        live.verify_assets()
        for slot in live.SLOTS:
            raw,expected=live.material(slot)
            self.assertEqual(live.review(slot,expected),"same")
            for changes in (dict(gap="0"),dict(token="wrong"),dict(relation="per_order"),
                            dict(citations=[]),dict(cause="campaign")):
                with self.assertRaises(ValueError):
                    live.review(slot,dict(expected,**changes))
        with self.assertRaises(ValueError):
            live.material(dict(live.SLOTS[0],request_sha256="0"*64))
