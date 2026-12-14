"""Independent negative checks of the new reviewer using actual Mock-run Receipts."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from backend.planning.checkpoint_models import PersistentStepReceipt
from backend.planning.dynamic_frontier_review_v2 import review

ROOT=Path(__file__).resolve().parents[1]/'eval/datasets/dynamic-frontier-acceptance-v2'


class FrontierSemanticNegativeTests(unittest.TestCase):
    def setUp(self):
        self.e=json.loads((ROOT/'mock-001/smoke/dynamic_reference/evidence.json').read_text())
        self.spec=json.loads((ROOT/'plan.json').read_text())['stages'][0]['specs']['dynamic_reference']

    def evaluate(self,e):
        return review(self.spec,e['raw_drafts'],e['result']['outcome'],
            [PersistentStepReceipt.model_validate_json(json.dumps(r)) for r in e['receipts']],
            [c['request'] for c in e['http']])

    def test_real_receipts_pass_and_in_equivalence(self):
        self.assertEqual(self.evaluate(self.e)['verdict'],'PASS')
        self.e['raw_drafts'][1]['steps'][0]['arguments']['filters'][0]['operator']='in'
        self.assertEqual(self.evaluate(self.e)['verdict'],'PASS')

    def test_wrong_number_unit_and_receipt_producer_fail(self):
        for field,value in [('value','999'),('unit','EUR')]:
            e=deepcopy(self.e);e['receipts'][1]['output']['rows'][0]['measures'][0]['result'][field]=value
            self.assertEqual(self.evaluate(e)['verdict'],'FAIL')
        e=deepcopy(self.e);e['receipts'][1]['step_id']='forged'
        self.assertEqual(self.evaluate(e)['verdict'],'FAIL')

    def test_wrong_intent_and_forged_reference_fail(self):
        for key,value in [('direction','lowest'),('measure','cost'),('limit',10)]:
            e=deepcopy(self.e);e['raw_drafts'][0]['steps'][0]['arguments'][key]=value
            self.assertEqual(self.evaluate(e)['verdict'],'FAIL')
        e=deepcopy(self.e);e['raw_drafts'][1]['steps'][0]['reference_token']='f'*64
        self.assertEqual(self.evaluate(e)['verdict'],'FAIL')

    def test_early_stop_or_extra_step_cannot_pass(self):
        e=deepcopy(self.e);e['raw_drafts']=e['raw_drafts'][:1]
        self.assertEqual(self.evaluate(e)['verdict'],'FAIL')
        e=deepcopy(self.e);extra=deepcopy(e['raw_drafts'][1]['steps'][0]);extra['step_id']='unrequested_extra'
        e['raw_drafts'][1]['steps'].append(extra)
        self.assertEqual(self.evaluate(e)['verdict'],'FAIL')
