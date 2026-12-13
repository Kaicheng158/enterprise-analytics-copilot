from pathlib import Path
from tempfile import TemporaryDirectory
import json
import shutil
import unittest

from scripts.audit_dynamic_live_evidence import audit


ROOT=Path(__file__).resolve().parents[1]/'eval/datasets/dynamic-live-acceptance-v2/live-001'


class DynamicLiveAuditTests(unittest.TestCase):
    def test_raw_evidence_and_costs_reproduce_without_regrading(self):
        report=audit(ROOT)
        self.assertEqual(report['raw_gate'],'FAIL')
        self.assertEqual(report['totals']['calls'],10)
        self.assertEqual(report['conservative_usd'],'0.0070221')
        self.assertFalse(report['verdicts_regraded'])
        self.assertEqual(report['real_replan_calls'],0)

    def test_frozen_reporting_discrepancy_is_visible_not_rewritten(self):
        report=audit(ROOT)
        self.assertEqual(len(report['normalization_discrepancies']),1)
        issue=report['normalization_discrepancies'][0]
        self.assertEqual(issue['raw_normalized'],0)
        self.assertAlmostEqual(issue['dimension_arithmetic'],1/3)

    def test_tampered_evidence_rejected(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)/'run';shutil.copytree(ROOT,root)
            path=root/'smoke/dynamic_reference/evidence.json'
            data=json.loads(path.read_text());data['raw_drafts'][0]['action']='blocked'
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(AssertionError,'case_evidence_sha_mismatch'):audit(root)
