"""Independent 05a.7 Mock acceptance; never opens a live provider connection."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import unittest

from scripts.verify_dynamic_mock import EvidenceResult

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT/'eval/datasets/dynamic-deepseek-adapter-v3'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists(): raise ValueError('evidence_output_exists')
    freeze = json.loads((FOLDER/'freeze.json').read_text())
    for path, expected in freeze['files'].items():
        if sha256((ROOT/path).read_bytes()).hexdigest() != expected:
            raise ValueError('dynamic_adapter_freeze_mismatch')
    policy = json.loads((FOLDER/'policy.json').read_text())
    from tests.db.test_dynamic_verified_handoff import DynamicVerifiedHandoffTests as DynamicAdapterIntegrationTests
    from tests.test_dynamic_deepseek_adapter import DynamicAdapterTests
    suite = unittest.TestSuite()
    for cls, group in ((DynamicAdapterIntegrationTests,'integration_cases'),(DynamicAdapterTests,'boundary_cases')):
        for name in policy[group]: suite.addTest(cls('test_'+name))
    result = EvidenceResult(); suite.run(result)
    expected = set(policy['integration_cases']+policy['boundary_cases'])
    hard = set(result.cases)==expected and result.wasSuccessful() and not result.skipped
    quality = 1.0 if result.cases.get('complete_chain')=='PASS' else 0.0
    evidence = dict(version='dynamic-deepseek-adapter-evidence-v1', created_at=datetime.now(timezone.utc).isoformat(),
        mode='mock_http_isolated_postgresql', paid_calls=0, freeze=freeze, cases=result.cases,
        tests_run=result.testsRun, schema_hard_core_pass=hard, semantic_fixture_quality=quality,
        verdict='PASS' if hard and quality>=policy['semantic_quality_threshold'] else 'FAIL',
        failure_count=len(result.failures), error_count=len(result.errors), skip_count=len(result.skipped),
        synthetic_traces=DynamicAdapterIntegrationTests.evidence)
    data=json.dumps(evidence,sort_keys=True,indent=2)+'\n'
    with args.output.open('x') as handle: handle.write(data)
    print(json.dumps(dict(verdict=evidence['verdict'],tests=result.testsRun,sha256=sha256(data.encode()).hexdigest(),paid_calls=0)))
    raise SystemExit(0 if evidence['verdict']=='PASS' else 1)


if __name__=='__main__': main()
