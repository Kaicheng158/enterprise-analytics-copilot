"""No live mode: freeze-checked Mock HTTP with real Dataset Tools and safety Gate."""
import argparse
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.verify_dynamic_mock import EvidenceResult

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'eval/datasets/dynamic-live-readiness-v2'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists():raise ValueError('evidence_output_exists')
    freeze=json.loads((FOLDER/'freeze.json').read_text())
    for name,expected in freeze['files'].items():
        if sha256((ROOT/name).read_bytes()).hexdigest()!=expected:raise ValueError('readiness_sha_mismatch')
    from tests.db.test_dynamic_real_tool_smoke_v2 import DynamicRealToolSmokeV2Tests as DynamicRealToolSmokeTests
    from tests.test_dynamic_live_review_v2 import DynamicLiveReviewV2Tests
    from tests.test_dynamic_live_harness import DynamicLiveHarnessTests
    from tests.db.test_dynamic_verified_handoff import DynamicVerifiedHandoffTests
    from tests.test_dynamic_deepseek_adapter import DynamicAdapterTests
    policy=json.loads((FOLDER/'policy.json').read_text())
    suite=unittest.TestSuite()
    for cls,group in [(DynamicRealToolSmokeTests,'real_tool_tests'),(DynamicLiveHarnessTests,'harness_tests'),
                      (DynamicVerifiedHandoffTests,'adapter_integration'),(DynamicAdapterTests,'adapter_boundary'),(DynamicLiveReviewV2Tests,'semantic_review')]:
        for name in policy[group]:suite.addTest(cls('test_'+name))
    # Individual constructor tests mock this symbol themselves; every actual
    # integration still uses an explicit synthetic HTTP opener, never live mode.
    result=EvidenceResult()
    with patch('backend.planning.deepseek_dataset_planner.urlopen',side_effect=AssertionError('paid_network_forbidden')):
        suite.run(result)
    expected=set(sum((policy[g] for g in ['real_tool_tests','harness_tests','adapter_integration','adapter_boundary','semantic_review']),[]))
    passed=set(result.cases)==expected and result.wasSuccessful() and not result.skipped
    traces=DynamicRealToolSmokeTests.evidence
    passed=passed and bool(traces) and all(t['review']['verdict']=='PASS' for t in traces)
    evidence=dict(version='dynamic-live-readiness-evidence-v2',time=datetime.now(timezone.utc).isoformat(),
        verdict='READY_FOR_SEPARATE_AUTHORIZATION' if passed else 'BLOCKED',paid_calls=0,
        actual_mode='mock_model_real_dataset_tools_isolated_postgresql',freeze=freeze,cases=result.cases,
        tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),skips=len(result.skipped),
        synthetic_real_tool_traces=traces,legacy_adapter_traces=DynamicVerifiedHandoffTests.evidence)
    data=json.dumps(evidence,sort_keys=True,indent=2)+'\n'
    with args.output.open('x') as f:f.write(data)
    print(json.dumps(dict(verdict=evidence['verdict'],tests=result.testsRun,paid_calls=0,sha256=sha256(data.encode()).hexdigest())))
    raise SystemExit(0 if passed else 1)


if __name__=='__main__':main()
