import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from scripts.run_dynamic_live_acceptance import save_new, review_missing_field, Capture


class DynamicLiveAcceptanceTests(unittest.TestCase):
    def test_evidence_exclusive_and_private(self):
        with TemporaryDirectory() as directory:
            path=Path(directory)/'evidence.json'
            save_new(path,{'synthetic':True})
            with self.assertRaises(FileExistsError):save_new(path,{})
            self.assertEqual(path.stat().st_mode & 0o777,0o600)

    def test_missing_field_requires_relevant_clarification(self):
        d=dict(phase='initial',action='needs_clarification',steps=[],reason_code='missing_field',clarification_codes=['missing_net_margin_field'])
        self.assertEqual(review_missing_field([d],'needs_clarification',[])['verdict'],'PASS')
        d['clarification_codes']=['payment_required']
        self.assertEqual(review_missing_field([d],'needs_clarification',[])['verdict'],'REVIEW_REQUIRED')
        self.assertEqual(review_missing_field([d],'completed',[object()])['verdict'],'FAIL')

    def test_capture_redacts_secret_without_serializing_headers(self):
        c=Capture(Path('.'),'synthetic-secret')
        self.assertEqual(c.clean({'text':'synthetic-secret'}),{'text':'[redacted]'})

    def test_preregistered_stage_budget(self):
        from scripts.run_dynamic_live_acceptance import ASSETS
        plan=json.loads((ASSETS/'plan.json').read_text())
        self.assertEqual(sum(s['max_calls'] for s in plan['stages']),16)
        self.assertEqual(plan['stages'][0]['max_calls'],5)
        self.assertEqual(plan['automatic_retries'],0)
